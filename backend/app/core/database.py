"""Async SQLAlchemy engine, Neon/PostgreSQL TLS configuration, and session dependency."""

import ssl
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

_CLOUD_SSL_HOST_SUFFIXES = (
    ".neon.tech",
    ".render.com",
    ".supabase.co",
    ".aws.neon.tech",
)
_ASYNCPG_STRIPPED_PARAMS = {
    "sslmode",
    "ssl",
    "channel_binding",
    "sslrootcert",
    "sslcert",
    "sslkey",
}


def should_require_db_ssl(raw_url: str, *, force_ssl: bool | None = None) -> bool:
    """Determine whether PostgreSQL TLS should be enforced for the target connection string."""
    if force_ssl is not None:
        return force_ssl

    parsed = urlparse(raw_url)
    query_params = {k.lower(): v.lower() for k, v in parse_qsl(parsed.query, keep_blank_values=True)}
    sslmode = query_params.get("sslmode", "")
    ssl_flag = query_params.get("ssl", "")

    if sslmode == "disable" or ssl_flag in {"false", "0", "disable"}:
        return False
    if sslmode in {"require", "verify-ca", "verify-full", "prefer"}:
        return True
    if ssl_flag in {"true", "1", "require"} or settings.DB_SSL_REQUIRE:
        return True

    hostname = (parsed.hostname or "").lower()
    return any(hostname.endswith(suffix) for suffix in _CLOUD_SSL_HOST_SUFFIXES)


def build_async_database_config(
    raw_url: str,
    *,
    force_ssl: bool | None = None,
) -> tuple[str, dict[str, Any]]:
    """Normalize a PostgreSQL URL for asyncpg and return (url, connect_args)."""
    parsed = urlparse(raw_url)
    scheme = parsed.scheme
    if scheme in {"postgres", "postgresql", "postgresql+psycopg", "postgresql+psycopg2"}:
        scheme = "postgresql+asyncpg"

    kept_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in _ASYNCPG_STRIPPED_PARAMS
    ]
    cleaned_url = urlunparse(
        parsed._replace(scheme=scheme, query=urlencode(kept_params, doseq=True))
    )
    connect_args: dict[str, Any] = {}
    if should_require_db_ssl(raw_url, force_ssl=force_ssl):
        connect_args["ssl"] = ssl.create_default_context()
    return cleaned_url, connect_args


ASYNC_DATABASE_URL, ASYNC_DB_CONNECT_ARGS = build_async_database_config(settings.DATABASE_URL)

engine = create_async_engine(
    ASYNC_DATABASE_URL,
    connect_args=ASYNC_DB_CONNECT_ARGS,
    echo=settings.DEBUG,
    pool_pre_ping=True,
    pool_size=max(1, int(settings.DB_POOL_SIZE)),
    max_overflow=max(0, int(settings.DB_MAX_OVERFLOW)),
    pool_timeout=max(5, int(settings.DB_POOL_TIMEOUT_SECONDS)),
    pool_recycle=max(60, int(settings.DB_POOL_RECYCLE_SECONDS)),
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session and ensure proper cleanup."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
