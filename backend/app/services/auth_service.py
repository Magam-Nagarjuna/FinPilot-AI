"""Authentication service handling registration, login, token rotation, logout, and profile."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppException
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    validate_password_strength,
    verify_password,
)
from app.models.intelligence import AuditLog
from app.models.user import RefreshToken, RevokedToken, User
from app.schemas.user import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    TokenPairResponse,
    UserCreate,
    UserRead,
    UserUpdate,
)

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


async def _issue_token_pair(
    db: AsyncSession,
    user: User,
) -> tuple[str, str, int, RefreshToken]:
    """Create a JWT access token and persist a hashed refresh token record."""
    access_token, expires_in = create_access_token(
        user_id=user.id,
        role=user.role,
        token_version=user.token_version,
    )
    raw_refresh = generate_refresh_token()
    refresh_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(raw_refresh),
        expires_at=_utc_now() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(refresh_record)
    await db.flush()
    return access_token, raw_refresh, expires_in, refresh_record


async def _revoke_all_user_refresh_tokens(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Revoke every active refresh session belonging to the specified user."""
    now = _utc_now()
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def register_user(db: AsyncSession, payload: UserCreate) -> AuthResponse:
    """Register a new standard user account and issue initial auth tokens."""
    normalized_email = payload.email.strip().lower()
    validate_password_strength(payload.password)

    existing = await db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise AppException(
            message="An account with this email already exists.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="email_already_registered",
        )

    user = User(
        email=normalized_email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        plan_label=payload.plan_label.strip(),
        role="user",  # Public registration always assigns standard 'user' role
        is_active=True,
        is_demo=False,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppException(
            message="An account with this email already exists.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="email_already_registered",
        ) from exc

    access_token, raw_refresh, expires_in, _ = await _issue_token_pair(db, user)
    db.add(
        AuditLog(
            user_id=user.id,
            event_type="user_registered",
            entity_type="user",
            entity_id=user.id,
            payload={"role": user.role},
        )
    )
    await db.commit()
    await db.refresh(user)
    logger.info("Registered new user account id=%s", user.id)

    return AuthResponse(
        user=UserRead.model_validate(user),
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
    )


async def authenticate_user(db: AsyncSession, payload: LoginRequest) -> AuthResponse:
    """Verify credentials and issue JWT access + refresh tokens."""
    normalized_email = payload.email.strip().lower()
    user = await db.scalar(select(User).where(User.email == normalized_email))

    if user is None or not verify_password(payload.password, user.hashed_password):
        raise AppException(
            message="Invalid email or password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_credentials",
        )

    if not user.is_active:
        raise AppException(
            message="User account is inactive.",
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="inactive_user",
        )

    access_token, raw_refresh, expires_in, _ = await _issue_token_pair(db, user)
    db.add(
        AuditLog(
            user_id=user.id,
            event_type="user_logged_in",
            entity_type="user",
            entity_id=user.id,
        )
    )
    await db.commit()
    await db.refresh(user)
    logger.info("Authenticated user id=%s", user.id)

    return AuthResponse(
        user=UserRead.model_validate(user),
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
    )


async def rotate_refresh_token(
    db: AsyncSession,
    raw_refresh_token: str,
) -> TokenPairResponse:
    """Atomically rotate a refresh token with row locking and reuse detection."""
    token_hash = hash_refresh_token(raw_refresh_token)
    now = _utc_now()

    stmt = (
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )
    existing_token = await db.scalar(stmt)

    if existing_token is None:
        raise AppException(
            message="Invalid or expired refresh token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_refresh_token",
        )

    # Reuse detection: an already-rotated token was replayed
    if existing_token.revoked_at is not None:
        if existing_token.replaced_by_token_id is not None:
            await _revoke_all_user_refresh_tokens(db, existing_token.user_id)
            db.add(
                AuditLog(
                    user_id=existing_token.user_id,
                    event_type="refresh_token_reuse_detected",
                    entity_type="refresh_token",
                    entity_id=existing_token.id,
                )
            )
            await db.commit()
            logger.warning(
                "Refresh token reuse detected for user id=%s; all sessions revoked.",
                existing_token.user_id,
            )
        raise AppException(
            message="Refresh token has already been used or revoked.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_refresh_token",
        )

    if existing_token.expires_at <= now:
        existing_token.revoked_at = now
        await db.commit()
        raise AppException(
            message="Invalid or expired refresh token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="expired_refresh_token",
        )

    user = await db.scalar(select(User).where(User.id == existing_token.user_id))
    if user is None:
        raise AppException(
            message="Invalid or expired refresh token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_refresh_token",
        )
    if not user.is_active:
        await _revoke_all_user_refresh_tokens(db, user.id)
        await db.commit()
        raise AppException(
            message="User account is inactive.",
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="inactive_user",
        )

    access_token, new_raw_refresh, expires_in, new_record = await _issue_token_pair(db, user)
    existing_token.revoked_at = now
    existing_token.replaced_by_token_id = new_record.id
    await db.commit()

    return TokenPairResponse(
        access_token=access_token,
        refresh_token=new_raw_refresh,
        expires_in=expires_in,
    )


async def logout_user(
    db: AsyncSession,
    current_user: User,
    raw_refresh_token: str,
    *,
    access_token_jti: str | None = None,
    access_token_exp: int | None = None,
) -> None:
    """Revoke the user's submitted refresh token session and active access token JTI."""
    token_hash = hash_refresh_token(raw_refresh_token)
    token_record = await db.scalar(
        select(RefreshToken)
        .where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.user_id == current_user.id,
        )
        .with_for_update()
    )

    if token_record is None:
        raise AppException(
            message="Refresh session not found for current user.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_refresh_token",
        )

    now = _utc_now()
    if token_record.revoked_at is None:
        token_record.revoked_at = now
    if access_token_jti:
        exp_dt = (
            datetime.fromtimestamp(int(access_token_exp), tz=UTC)
            if access_token_exp is not None
            else now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        )
        await db.execute(
            pg_insert(RevokedToken)
            .values(
                jti=access_token_jti,
                user_id=current_user.id,
                expires_at=exp_dt,
                revoked_at=now,
            )
            .on_conflict_do_nothing(index_elements=[RevokedToken.jti])
        )
    db.add(
        AuditLog(
            user_id=current_user.id,
            event_type="user_logged_out",
            entity_type="refresh_token",
            entity_id=token_record.id,
        )
    )
    await db.commit()
    logger.info("Logged out user id=%s", current_user.id)


async def update_user_profile(
    db: AsyncSession,
    current_user: User,
    payload: UserUpdate,
) -> UserRead:
    """Update allowed profile fields for the authenticated user."""
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.plan_label is not None:
        current_user.plan_label = payload.plan_label.strip()

    await db.commit()
    await db.refresh(current_user)
    return UserRead.model_validate(current_user)


async def change_user_password(
    db: AsyncSession,
    current_user: User,
    payload: ChangePasswordRequest,
) -> None:
    """Verify current password, update password hash, and revoke all refresh sessions."""
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise AppException(
            message="Current password is incorrect.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_credentials",
        )

    if payload.current_password == payload.new_password:
        raise AppException(
            message="New password must differ from your current password.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="invalid_password_change",
        )

    validate_password_strength(payload.new_password)

    current_user.hashed_password = hash_password(payload.new_password)
    current_user.token_version += 1
    await _revoke_all_user_refresh_tokens(db, current_user.id)
    db.add(
        AuditLog(
            user_id=current_user.id,
            event_type="password_changed",
            entity_type="user",
            entity_id=current_user.id,
        )
    )
    await db.commit()
    logger.info("Password changed and refresh sessions revoked for user id=%s", current_user.id)
