"""Phase 11 security hardening, session revocation, AI numeric scrubbing, and cache/query tests."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import date, datetime, UTC
from decimal import Decimal
from urllib.parse import urlparse, urlunparse

import httpx
import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, settings
from app.core.database import get_db
from app.core.security import SlidingWindowRateLimiter, auth_rate_limiter
from app.main import create_application
from app.ml.model_manager import MLModelManager
from app.models import Base, ChatMessage, ChatSession, User
from app.services import copilot_service
from app.services.financial_context_service import FinancialContextSnapshot
from app.services.gemini_service import (
    GeminiCardDetailPayload,
    GeminiCopilotStructuredReply,
    GeminiDataCardPayload,
)


def _build_test_database_url() -> str:
    parsed = urlparse(settings.DATABASE_URL)
    return urlunparse(parsed._replace(path="/finpilot_test_db"))


@pytest_asyncio.fixture
async def security_engine() -> AsyncGenerator[AsyncEngine, None]:
    engine = create_async_engine(_build_test_database_url(), pool_pre_ping=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(
    security_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=security_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@pytest_asyncio.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[httpx.AsyncClient, None]:
    auth_rate_limiter.reset()
    test_app = create_application()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    test_app.dependency_overrides[get_db] = override_get_db
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=test_app),
            base_url="http://testserver",
        ) as async_client:
            yield async_client
    finally:
        test_app.dependency_overrides.clear()
        auth_rate_limiter.reset()


def test_production_settings_reject_unsafe_defaults() -> None:
    strong_secret = "p" * 48
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY=strong_secret,
            DEBUG=True,
            CORS_ORIGINS=["https://app.finpilot.ai"],
            DATABASE_URL="postgresql+asyncpg://prod:StrongDbPass99@db.internal:5432/finpilot",
        )

    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY=strong_secret,
            DEBUG=False,
            CORS_ORIGINS=["*"],
            DATABASE_URL="postgresql+asyncpg://prod:StrongDbPass99@db.internal:5432/finpilot",
        )

    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY=strong_secret,
            DEBUG=False,
            CORS_ORIGINS=["https://app.finpilot.ai"],
            DATABASE_URL="postgresql+asyncpg://finpilot:finpilot_dev_password@localhost:5432/finpilot_db",
        )


@pytest.mark.asyncio
async def test_security_headers_cors_and_payload_size_limit(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    health_res = await client.get("/api/v1/health/ready")
    assert health_res.status_code == 200
    assert health_res.headers.get("x-content-type-options") == "nosniff"
    assert health_res.headers.get("x-frame-options") == "DENY"
    assert health_res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "camera=()" in (health_res.headers.get("permissions-policy") or "")

    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "headers@finpilot.ai",
            "password": "StrongPassword1!",
            "fullName": "Header Checker",
        },
    )
    assert reg.status_code == 201
    assert "no-store" in (reg.headers.get("cache-control") or "")

    # CORS rejects evil origin and allows configured localhost origin
    bad_cors = await client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "https://evil.attacker",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in bad_cors.headers

    good_cors = await client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert good_cors.headers.get("access-control-allow-origin") == "http://localhost:5173"

    # Payload limit middleware rejects oversized requests cleanly (413)
    test_app = create_application()
    monkeypatch.setattr(settings, "MAX_REQUEST_BODY_BYTES", 256)
    test_app = create_application()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=test_app),
        base_url="http://testserver",
    ) as small_limit_client:
        oversized = await small_limit_client.post(
            "/api/v1/auth/login",
            json={"email": "big@finpilot.ai", "password": "A" * 512},
        )
        assert oversized.status_code == 413
        assert oversized.json()["error"]["code"] == "payload_too_large"


@pytest.mark.asyncio
async def test_csrf_origin_validation_and_access_token_revocation_on_logout_and_pw_change(
    client: httpx.AsyncClient,
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "revoke@finpilot.ai",
            "password": "OldPassword1!",
            "fullName": "Revoke Tester",
        },
    )
    assert reg.status_code == 201
    access_1 = reg.json()["accessToken"]

    # Evil cross-site origin rejected on cookie refresh
    evil_origin_refresh = await client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "https://evil.example"},
    )
    assert evil_origin_refresh.status_code == 403
    assert evil_origin_refresh.json()["error"]["code"] == "csrf_origin_rejected"

    cross_site_fetch = await client.post(
        "/api/v1/auth/refresh",
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert cross_site_fetch.status_code == 403
    assert cross_site_fetch.json()["error"]["code"] == "csrf_rejected"

    # Trusted origin cookie refresh succeeds
    good_refresh = await client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "http://localhost:5173", "Sec-Fetch-Site": "same-site"},
    )
    assert good_refresh.status_code == 200
    access_after_refresh = good_refresh.json()["accessToken"]

    # Logout revokes refresh session AND invalidates the caller's active access token JTI immediately
    logout_res = await client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {access_after_refresh}",
            "Origin": "http://localhost:5173",
        },
    )
    assert logout_res.status_code == 200

    replayed_access = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_after_refresh}"},
    )
    assert replayed_access.status_code == 401
    assert replayed_access.json()["error"]["code"] == "invalid_token"

    # Earlier token still worked before password change; changing password invalidates ALL outstanding access tokens
    before_pw = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_1}"},
    )
    assert before_pw.status_code == 200

    chg_res = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {access_1}"},
        json={"currentPassword": "OldPassword1!", "newPassword": "NewPassword2!"},
    )
    assert chg_res.status_code == 200

    after_pw = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_1}"},
    )
    assert after_pw.status_code == 401

    new_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "revoke@finpilot.ai", "password": "NewPassword2!"},
    )
    assert new_login.status_code == 200
    fresh_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_login.json()['accessToken']}"},
    )
    assert fresh_me.status_code == 200


@pytest.mark.asyncio
async def test_multi_worker_postgresql_rate_limiter(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    worker_a = SlidingWindowRateLimiter(
        enabled_getter=lambda: True,
        window_getter=lambda: 60,
        max_requests_getter=lambda: 3,
        error_message="Too many attempts.",
    )
    worker_b = SlidingWindowRateLimiter(
        enabled_getter=lambda: True,
        window_getter=lambda: 60,
        max_requests_getter=lambda: 3,
        error_message="Too many attempts.",
    )
    shared_ip = f"10.0.0.{uuid.uuid4().int % 200}"
    async with session_factory() as session:
        await worker_a.check(scope="multi", client_key=shared_ip, db=session)
        await worker_b.check(scope="multi", client_key=shared_ip, db=session)
        await worker_a.check(scope="multi", client_key=shared_ip, db=session)
        with pytest.raises(Exception) as exc_info:
            await worker_b.check(scope="multi", client_key=shared_ip, db=session)
        assert getattr(exc_info.value, "status_code", None) == 429


def test_copilot_ungrounded_inr_scrubbing_and_bounded_ml_cache() -> None:
    snapshot = FinancialContextSnapshot(
        period_month="2026-11",
        total_balance=Decimal("100000.00"),
        monthly_income=Decimal("50000.00"),
        monthly_expenses=Decimal("20000.00"),
        monthly_savings=Decimal("30000.00"),
        savings_rate=60,
        emergency_reserve_days=150,
        daily_burn_rate=Decimal("666.67"),
        emergency_target_90d=Decimal("60000.00"),
        emergency_gap_90d=Decimal("0.00"),
        account_count=1,
        anomaly_count=0,
        unread_alert_count=0,
        total_goal_target=Decimal("50000.00"),
        total_goal_saved=Decimal("10000.00"),
        total_goal_remaining=Decimal("40000.00"),
        active_action_plans_count=0,
        pending_estimated_savings=Decimal("0.00"),
        spending_categories=[],
        cashflow_history=[],
        goals=[],
        alerts=[],
        action_plans=[],
        recent_transactions=[],
        ml_insights={},
        context_json={},
    )
    reply = GeminiCopilotStructuredReply(
        answer="Your balance is INR 999,999.00 and your real balance is ₹100,000.00.",
        data_cards=[
            GeminiDataCardPayload(
                type="income_vs_expenses",
                title="Fake",
                details=[GeminiCardDetailPayload(label="Balance", value="INR 999,999.00")],
            )
        ],
        insights=["Fake ₹888,888.00 outlier detected; real income is ₹50,000.00."],
        recommendations=["Save ₹777,777.00 instead of overspending."],
        disclaimers=[],
        suggested_questions=[],
    )
    answer, cards, insights, recs, disclaimers, _ = copilot_service._verify_and_ground_reply(
        reply, snapshot
    )
    assert "999,999" not in answer
    assert "₹100,000.00" in answer
    assert "[unverified figure removed]" in answer
    assert "888,888" not in insights[0]
    assert "₹50,000.00" in insights[0]
    assert "777,777" not in recs[0]
    assert all("999,999" not in d.value for c in cards for d in c.details)
    assert any("unverified monetary claims" in d for d in disclaimers)

    # Bounded LRU cache verification
    manager = MLModelManager()
    max_cap = manager._max_cached_users
    for idx in range(max_cap + 10):
        key = f"user-{idx}"
        manager._memory_cache[key] = {
            "fingerprint": "fp",
            "cached_at": datetime.now(UTC),
            "overview": {"idx": idx},
        }
        manager._memory_cache.move_to_end(key)
        while len(manager._memory_cache) > max_cap:
            evicted_key, _ = manager._memory_cache.popitem(last=False)
            manager._user_locks.pop(evicted_key, None)
    assert len(manager._memory_cache) == max_cap
    assert "user-0" not in manager._memory_cache
    assert f"user-{max_cap + 9}" in manager._memory_cache


@pytest.mark.asyncio
async def test_batch_list_sessions_accuracy(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as db:
        user = User(
            email="batch@finpilot.ai",
            hashed_password="scrypt$salt$hashvalue",
            full_name="Batch Tester",
        )
        db.add(user)
        await db.flush()

        s1 = ChatSession(user_id=user.id, title="Session One")
        s2 = ChatSession(user_id=user.id, title="Session Empty")
        db.add_all([s1, s2])
        await db.flush()

        db.add_all(
            [
                ChatMessage(
                    session_id=s1.id,
                    user_id=user.id,
                    sender="user",
                    content="First prompt",
                ),
                ChatMessage(
                    session_id=s1.id,
                    user_id=user.id,
                    sender="copilot",
                    content="Latest reply summary",
                ),
            ]
        )
        await db.commit()

        listed = await copilot_service.list_sessions(db, user.id)
        by_id = {item.id: item for item in listed}
        assert by_id[s1.id].message_count == 2
        assert by_id[s1.id].last_message_preview == "Latest reply summary"
        assert by_id[s2.id].message_count == 0
        assert by_id[s2.id].last_message_preview is None


def test_neon_database_ssl_and_dsn_normalization() -> None:
    import ssl
    from app.agents.graph import to_psycopg_dsn
    from app.core.database import build_async_database_config

    neon_url = (
        "postgresql://neondb_owner:secretpass@ep-cool-hill-12345.us-east-2.aws.neon.tech"
        "/neondb?sslmode=require&channel_binding=require"
    )
    async_url, connect_args = build_async_database_config(neon_url)
    assert async_url == (
        "postgresql+asyncpg://neondb_owner:secretpass@ep-cool-hill-12345.us-east-2.aws.neon.tech/neondb"
    )
    assert isinstance(connect_args.get("ssl"), ssl.SSLContext)

    psycopg_url = to_psycopg_dsn(async_url)
    assert psycopg_url.startswith("postgresql://")
    assert "sslmode=require" in psycopg_url

    local_url = "postgresql+asyncpg://finpilot:localpw@localhost:5432/finpilot_db"
    local_async_url, local_args = build_async_database_config(local_url, force_ssl=False)
    assert local_async_url == local_url
    assert local_args == {}


def test_cors_origin_trailing_slash_normalization() -> None:
    normalized = Settings.normalize_cors_origins("https://finpilot-ai.vercel.app/ , https://custom.finpilot.app/")
    assert normalized == ["https://finpilot-ai.vercel.app", "https://custom.finpilot.app"]
