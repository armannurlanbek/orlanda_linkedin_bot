import json
from typing import Any
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse, StreamingResponse

from app.agent.graph import run_agent_turn
from app.auth import require_bearer_token
from app.config import settings
from app.db import SessionLocal
from app.memory.repository import ChatMemoryRepository
from app.models import GenerationRun, StylePost, StylePostEmbedding
from app.rate_limit import limiter
from app.retrieval import embed_text
from app.schemas import (
    ChatGenerateRequest,
    ChatGenerateResponse,
    HealthResponse,
    PostCard,
    StyleIngestRequest,
    StyleIngestResponse,
)


app = FastAPI(title="Roman LinkedIn Style RAG API", version="0.1.0")
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RateLimitExceeded)
def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded."})


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _compute_cost(tokens_in: int, tokens_out: int) -> float:
    return round(
        (tokens_in / 1_000_000.0) * settings.input_token_price_per_1m
        + (tokens_out / 1_000_000.0) * settings.output_token_price_per_1m,
        8,
    )


def _run_turn(payload: ChatGenerateRequest, db: Session) -> ChatGenerateResponse:
    if not settings.openai_api_key:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY is not configured.")

    memory = ChatMemoryRepository(db)
    session = memory.get_or_create_session(payload.chatId)
    memory.save_user_message(session_id=session.id, content=payload.message)
    history = memory.load_recent_history(session_id=session.id, limit=settings.max_history_messages)
    summary = memory.get_memory_summary(session_id=session.id)

    turn = run_agent_turn(
        db=db,
        session_id=session.id,
        user_message=payload.message,
        history=history,
        memory_summary=summary,
        requested_language=payload.language,
        requested_post_type=payload.postType,
        requested_k=payload.k,
        requested_mode=payload.mode,
    )
    memory.save_assistant_message(session_id=session.id, content=turn.content)
    memory.refresh_memory_summary(session_id=session.id, recent_limit=settings.max_history_messages)

    db.add(
        GenerationRun(
            session_id=session.id,
            model=settings.openai_model,
            mode=turn.mode,
            input_message=payload.message,
            output_text=turn.content,
            retrieved_post_ids=turn.retrieved_post_ids,
            tokens_in=turn.tokens_in,
            tokens_out=turn.tokens_out,
            cost_usd=_compute_cost(tokens_in=turn.tokens_in, tokens_out=turn.tokens_out),
            llm_calls=turn.llm_calls,
            tool_calls=turn.tool_calls,
            prompt_version=turn.prompt_version,
            prompt_json=turn.prompt_payload,
        )
    )
    db.commit()

    posts = None
    if turn.mode in {"draft", "edit"}:
        posts = [PostCard(id=str(uuid4()), content=turn.content)]

    return ChatGenerateResponse(
        mode=turn.mode, content=turn.content, posts=posts, traceSteps=turn.trace_steps
    )


@app.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)) -> HealthResponse:
    try:
        db.execute(text("SELECT 1"))
        return HealthResponse(status="ok", db="ok")
    except Exception:
        return HealthResponse(status="degraded", db="error")


@app.post("/style/ingest", response_model=StyleIngestResponse)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def style_ingest(
    request: Request,
    payload: StyleIngestRequest,
    _token: str = Depends(require_bearer_token),
    db: Session = Depends(get_db),
) -> StyleIngestResponse:
    client = OpenAI(api_key=settings.openai_api_key)

    post = StylePost(
        source_type=payload.sourceType,
        source_ref=payload.sourceRef,
        language=payload.language,
        post_type=payload.postType,
        content=payload.content.strip(),
    )
    db.add(post)
    db.flush()

    embedding = embed_text(client, payload.content)
    db.add(
        StylePostEmbedding(
            style_post_id=post.id,
            embedding=embedding,
            embedding_model=settings.embedding_model,
        )
    )
    db.commit()

    return StyleIngestResponse(stylePostId=post.id, embeddingModel=settings.embedding_model)


@app.post("/chat/generate", response_model=ChatGenerateResponse)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def chat_generate(
    request: Request,
    payload: ChatGenerateRequest,
    _token: str = Depends(require_bearer_token),
    db: Session = Depends(get_db),
) -> ChatGenerateResponse:
    return _run_turn(payload=payload, db=db)


@app.post("/chat/generate/stream")
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def chat_generate_stream(
    request: Request,
    payload: ChatGenerateRequest,
    _token: str = Depends(require_bearer_token),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    def event_stream() -> Any:
        response = _run_turn(payload=payload, db=db)
        yield f"event: trace\ndata: {json.dumps({'traceSteps': response.traceSteps or []}, ensure_ascii=False)}\n\n"
        yield (
            "event: final\n"
            f"data: {json.dumps(response.model_dump(), ensure_ascii=False)}\n\n"
        )

    return StreamingResponse(event_stream(), media_type="text/event-stream")
