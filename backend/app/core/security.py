"""Security primitives: password hashing, JWT tokens, rate limiting, and RBAC dependencies."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import ExpiredSignatureError, InvalidTokenError
from sqlalchemy import case, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import AppException
from app.models.user import RateLimitBucket, RevokedToken, User

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_KEY_LEN = 64

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using salted scrypt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        plain_password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_KEY_LEN,
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash in constant time."""
    if not plain_password or not hashed_password:
        return False
    parts = hashed_password.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected_digest = bytes.fromhex(parts[2])
    except ValueError:
        return False

    computed_digest = hashlib.scrypt(
        plain_password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=len(expected_digest),
    )
    return hmac.compare_digest(computed_digest, expected_digest)


def validate_password_strength(password: str) -> None:
    """Enforce baseline password complexity requirements."""
    if len(password) < 8 or len(password) > 128:
        raise AppException(
            message="Password must be between 8 and 128 characters.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="weak_password",
        )
    has_letter = any(ch.isalpha() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    if not (has_letter and has_digit):
        raise AppException(
            message="Password must include at least one letter and one digit.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="weak_password",
        )


def create_access_token(
    user_id: uuid.UUID,
    role: str,
    expires_delta: timedelta | None = None,
    token_version: int = 1,
) -> tuple[str, int]:
    """Generate a signed JWT access token and return (token, expires_in_seconds)."""
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    expires_at = now + delta
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "tv": token_version,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, max(1, int(delta.total_seconds()))


def decode_access_token(token: str) -> dict[str, Any]:
    """Validate JWT signature, expiration, subject UUID, and token type."""
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
        if payload.get("type") != "access":
            raise ValueError("Invalid token type.")
        uuid.UUID(str(payload.get("sub")))
        return payload
    except (ExpiredSignatureError, InvalidTokenError, ValueError) as exc:
        raise AppException(
            message="Could not validate authentication credentials.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_token",
        ) from exc


def generate_refresh_token() -> str:
    """Generate a cryptographically random opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    """Hash a raw refresh token using SHA-256 before database storage or lookup."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class SlidingWindowRateLimiter:
    """Rate limiter using shared PostgreSQL buckets in multi-worker deployments with in-memory fallback."""

    def __init__(
        self,
        *,
        enabled_getter: Callable[[], bool],
        window_getter: Callable[[], int],
        max_requests_getter: Callable[[], int],
        error_message: str,
    ) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()
        self._generation = 0
        self._enabled_getter = enabled_getter
        self._window_getter = window_getter
        self._max_requests_getter = max_requests_getter
        self._error_message = error_message

    async def check(
        self,
        scope: str,
        client_key: str,
        db: AsyncSession | None = None,
    ) -> None:
        if not self._enabled_getter():
            return
        window = max(1, self._window_getter())
        max_attempts = max(1, self._max_requests_getter())
        bucket_key = f"{scope}:{client_key}"

        bind = getattr(db, "bind", None) if db is not None else None
        if (
            isinstance(bind, AsyncEngine)
            and getattr(bind.dialect, "name", "") == "postgresql"
        ):
            pg_key = f"{bucket_key}:g{self._generation}"[:180]
            now_dt = datetime.now(UTC)
            cutoff_dt = now_dt - timedelta(seconds=window)
            stmt = pg_insert(RateLimitBucket).values(
                bucket_key=pg_key,
                window_started_at=now_dt,
                request_count=1,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=[RateLimitBucket.bucket_key],
                set_={
                    "window_started_at": case(
                        (RateLimitBucket.window_started_at <= cutoff_dt, now_dt),
                        else_=RateLimitBucket.window_started_at,
                    ),
                    "request_count": case(
                        (RateLimitBucket.window_started_at <= cutoff_dt, 1),
                        else_=RateLimitBucket.request_count + 1,
                    ),
                },
            ).returning(RateLimitBucket.request_count)
            try:
                async with bind.begin() as conn:
                    count = int((await conn.execute(stmt)).scalar_one())
            except Exception:
                # Fall back to in-memory limiter if bucket table isn't initialized in an isolated unit test
                count = await self._check_in_memory(bucket_key, window, max_attempts)
            else:
                if count > max_attempts:
                    raise AppException(
                        message=self._error_message,
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        error_code="rate_limit_exceeded",
                    )
                return

        await self._check_in_memory(bucket_key, window, max_attempts)

    async def _check_in_memory(
        self,
        bucket_key: str,
        window: int,
        max_attempts: int,
    ) -> int:
        now = time.monotonic()
        async with self._lock:
            entries = self._buckets[bucket_key]
            cutoff = now - window
            while entries and entries[0] <= cutoff:
                entries.popleft()
            if len(entries) >= max_attempts:
                raise AppException(
                    message=self._error_message,
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    error_code="rate_limit_exceeded",
                )
            entries.append(now)
            return len(entries)

    def reset(self) -> None:
        """Clear rate-limit counters and advance bucket generation (for test isolation)."""
        self._buckets.clear()
        self._generation += 1


AuthRateLimiter = SlidingWindowRateLimiter

auth_rate_limiter = SlidingWindowRateLimiter(
    enabled_getter=lambda: settings.AUTH_RATE_LIMIT_ENABLED,
    window_getter=lambda: settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    max_requests_getter=lambda: settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS,
    error_message="Too many authentication attempts. Please try again later.",
)

copilot_rate_limiter = SlidingWindowRateLimiter(
    enabled_getter=lambda: settings.COPILOT_RATE_LIMIT_ENABLED,
    window_getter=lambda: settings.COPILOT_RATE_LIMIT_WINDOW_SECONDS,
    max_requests_getter=lambda: settings.COPILOT_RATE_LIMIT_MAX_REQUESTS,
    error_message="Too many AI Copilot requests. Please wait a moment before sending another prompt.",
)

agent_rate_limiter = SlidingWindowRateLimiter(
    enabled_getter=lambda: settings.AGENT_RATE_LIMIT_ENABLED,
    window_getter=lambda: settings.AGENT_RATE_LIMIT_WINDOW_SECONDS,
    max_requests_getter=lambda: settings.AGENT_RATE_LIMIT_MAX_REQUESTS,
    error_message="Too many AI Agent workflow requests. Please wait briefly before trying again.",
)

analytics_rate_limiter = SlidingWindowRateLimiter(
    enabled_getter=lambda: settings.ANALYTICS_RATE_LIMIT_ENABLED,
    window_getter=lambda: settings.ANALYTICS_RATE_LIMIT_WINDOW_SECONDS,
    max_requests_getter=lambda: settings.ANALYTICS_RATE_LIMIT_MAX_REQUESTS,
    error_message="Too many analytics requests. Please wait briefly before retrying.",
)

analytics_retrain_rate_limiter = SlidingWindowRateLimiter(
    enabled_getter=lambda: settings.ANALYTICS_RATE_LIMIT_ENABLED,
    window_getter=lambda: settings.ANALYTICS_RETRAIN_WINDOW_SECONDS,
    max_requests_getter=lambda: settings.ANALYTICS_RETRAIN_MAX_REQUESTS,
    error_message="Too many ML retraining requests. Please wait before triggering another retrain.",
)


def rate_limit_auth(scope: str) -> Callable[[Request, AsyncSession], Any]:
    """FastAPI dependency enforcing configurable rate limits per client IP and endpoint."""

    async def _dependency(
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> None:
        # Rely on request.client.host resolved safely by Uvicorn ProxyHeadersMiddleware
        # from trusted private reverse-proxy subnets rather than raw spoofable headers.
        if request.client is not None and request.client.host:
            client_ip = request.client.host
        else:
            client_ip = "unknown"
        await auth_rate_limiter.check(scope=scope, client_key=client_ip, db=db)

    return _dependency


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Resolve and validate the authenticated User from the Bearer JWT access token."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppException(
            message="Authentication credentials were not provided.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="not_authenticated",
        )

    payload = decode_access_token(credentials.credentials)
    user_id = uuid.UUID(str(payload["sub"]))

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise AppException(
            message="Could not validate authentication credentials.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_token",
        )

    token_version = payload.get("tv")
    if token_version is not None and int(token_version) != user.token_version:
        raise AppException(
            message="Session has been invalidated. Please sign in again.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_token",
        )

    jti = payload.get("jti")
    if isinstance(jti, str) and jti:
        revoked = await db.scalar(select(RevokedToken.jti).where(RevokedToken.jti == jti))
        if revoked is not None:
            raise AppException(
                message="Session has been revoked. Please sign in again.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                error_code="invalid_token",
            )
    return user


async def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Ensure the authenticated user account is active."""
    if not current_user.is_active:
        raise AppException(
            message="User account is inactive.",
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="inactive_user",
        )
    return current_user


async def rate_limit_copilot(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Enforce configurable per-user rate limiting on Copilot prompts."""
    await copilot_rate_limiter.check(scope="copilot", client_key=str(current_user.id), db=db)
    return current_user


async def rate_limit_agent(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Enforce configurable per-user rate limiting on Agent workflow mutations."""
    await agent_rate_limiter.check(scope="agent", client_key=str(current_user.id), db=db)
    return current_user


async def rate_limit_analytics(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Enforce per-user rate limiting on ML analytics endpoints."""
    await analytics_rate_limiter.check(scope="analytics", client_key=str(current_user.id), db=db)
    return current_user


async def rate_limit_analytics_retrain(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Enforce tighter per-user rate limiting on ML model retraining."""
    await analytics_retrain_rate_limiter.check(
        scope="analytics_retrain", client_key=str(current_user.id), db=db
    )
    return current_user


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    """Dependency factory enforcing one or more authorized user roles."""

    async def _role_guard(
        current_user: User = Depends(get_current_active_user),
    ) -> User:
        if current_user.role not in allowed_roles:
            raise AppException(
                message="Insufficient permissions for this resource.",
                status_code=status.HTTP_403_FORBIDDEN,
                error_code="forbidden",
            )
        return current_user

    return _role_guard


require_admin = require_roles("admin")
