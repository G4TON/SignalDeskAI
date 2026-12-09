"""Shared FastAPI dependencies: authentication, revocation, rate limiting, and idempotency."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import SlidingWindowRateLimiter, decode_access_token
from app.db.models import IdempotencyRecord, RevokedToken, User
from app.db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)
_rate_limiter = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)


def enforce_rate_limit(request: Request) -> None:
    """Enforce per-client sliding-window rate limit."""
    client_ip = request.client.host if request.client else "unknown"
    limit = get_settings().rate_limit_per_minute
    if not _rate_limiter.allow(client_ip, max_requests=limit):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please slow down requests.",
        )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate caller via bearer JWT and verify token has not been revoked."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required.",
        )
    try:
        payload = decode_access_token(credentials.credentials)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired token: {exc}",
        ) from exc

    revoked = db.get(RevokedToken, payload["jti"])
    if revoked is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has been revoked.",
        )

    user = db.get(User, payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or does not exist.",
        )
    return user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """Return authenticated user if Bearer token is provided, else None."""
    if not credentials:
        return None
    return get_current_user(credentials=credentials, db=db)


def check_idempotency(
    db: Session,
    *,
    user_id: str,
    endpoint: str,
    idempotency_key: str | None,
    payload: Any,
) -> dict[str, Any] | None:
    """Return cached response if idempotency key was already processed with same body."""
    if not idempotency_key:
        return None
    req_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    existing = db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.user_id == user_id,
            IdempotencyRecord.endpoint == endpoint,
            IdempotencyRecord.idempotency_key == idempotency_key,
        )
    )
    if existing:
        if existing.request_hash != req_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-Key reused with different request payload.",
            )
        return existing.response_body
    return None


def store_idempotency(
    db: Session,
    *,
    user_id: str,
    endpoint: str,
    idempotency_key: str | None,
    payload: Any,
    response_status: int,
    response_body: dict[str, Any],
) -> None:
    """Persist idempotency response record for safe client retries."""
    if not idempotency_key:
        return
    req_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    db.add(
        IdempotencyRecord(
            user_id=user_id,
            endpoint=endpoint,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            response_status=response_status,
            response_body=response_body,
            created_at=datetime.now(UTC),
        )
    )
    db.flush()


def get_idempotency_key(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str | None:
    return idempotency_key
