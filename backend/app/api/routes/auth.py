"""Authentication and access revocation endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import bearer_scheme, enforce_rate_limit, get_current_user
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.models import RevokedToken, User
from app.db.session import get_db
from app.schemas.api import AuthTokenResponse, UserLoginRequest, UserPublic, UserRegisterRequest
from app.services.audit import record_audit_event

router = APIRouter(prefix="/auth", tags=["Auth"], dependencies=[Depends(enforce_rate_limit)])


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(body: UserRegisterRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    existing = db.scalar(select(User).where(User.email == body.email))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email is already registered."
        )
    user = User(
        email=body.email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.flush()

    token, _, _ = create_access_token(user.user_id)
    record_audit_event(
        db,
        action="USER_REGISTERED",
        resource_type="user",
        resource_id=user.user_id,
        actor_user_id=user.user_id,
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=get_settings().access_token_expire_minutes * 60,
        user=UserPublic.model_validate(user),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(body: UserLoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    token, _, _ = create_access_token(user.user_id)
    record_audit_event(
        db,
        action="USER_LOGGED_IN",
        resource_type="user",
        resource_id=user.user_id,
        actor_user_id=user.user_id,
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=get_settings().access_token_expire_minutes * 60,
        user=UserPublic.model_validate(user),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    if credentials:
        payload = decode_access_token(credentials.credentials)
        jti = payload["jti"]
        if not db.get(RevokedToken, jti):
            db.add(
                RevokedToken(
                    jti=jti,
                    user_id=user.user_id,
                    expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=UTC),
                )
            )
            record_audit_event(
                db,
                action="USER_LOGGED_OUT",
                resource_type="user",
                resource_id=user.user_id,
                actor_user_id=user.user_id,
            )


@router.get("/me", response_model=UserPublic)
def me(user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic.model_validate(user)
