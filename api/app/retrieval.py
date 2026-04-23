from dataclasses import dataclass

from openai import OpenAI
from sqlalchemy.orm import Session

from app.config import settings
from app.models import StylePost, StylePostEmbedding


@dataclass
class RetrievedStylePost:
    id: str
    content: str
    language: str | None
    post_type: str | None
    score: float


def embed_text(client: OpenAI, text: str) -> list[float]:
    response = client.embeddings.create(
        model=settings.embedding_model,
        input=text,
    )
    return list(response.data[0].embedding)


def retrieve_style_posts(
    db: Session,
    openai_client: OpenAI,
    query_text: str,
    requested_post_type: str | None,
    k: int,
) -> list[RetrievedStylePost]:
    query_embedding = embed_text(openai_client, query_text)

    candidate_pool = max(k, settings.retrieval_candidate_pool)
    rows: list[tuple[StylePost, float]] = (
        db.query(
            StylePost,
            StylePostEmbedding.embedding.cosine_distance(query_embedding).label("distance"),
        )
        .join(StylePostEmbedding, StylePostEmbedding.style_post_id == StylePost.id)
        .order_by("distance")
        .limit(candidate_pool)
        .all()
    )

    normalized_requested_type = (requested_post_type or "").strip().lower()
    ranked: list[RetrievedStylePost] = []
    for post, distance in rows:
        score = float(distance)
        if normalized_requested_type and (post.post_type or "").strip().lower() == normalized_requested_type:
            score -= settings.post_type_boost
        ranked.append(
            RetrievedStylePost(
                id=post.id,
                content=post.content,
                language=post.language,
                post_type=post.post_type,
                score=score,
            )
        )

    ranked.sort(key=lambda item: item.score)
    return ranked[:k]
