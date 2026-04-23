from app.config import settings


def clamp_k(value: int | None) -> int:
    if value is None:
        return settings.default_retrieval_k
    return max(1, min(value, settings.max_retrieval_k))
