from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings


def rate_limit_key(request: Request) -> str:
    token = getattr(request.state, "auth_token", None)
    if token:
        return f"token:{token}"
    return f"ip:{get_remote_address(request)}"


limiter = Limiter(key_func=rate_limit_key, default_limits=[f"{settings.rate_limit_per_minute}/minute"])
