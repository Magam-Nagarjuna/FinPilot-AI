"""Comprehensive PostgreSQL integration and security tests for JWT auth & RBAC."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta
from urllib.parse import urlparse, urlunparse

import httpx
import pytest
import pytest_asyncio
from fastapi import APIRouter, Depends
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, settings
from app.core.database import get_db
from app.core.security import (
    auth_rate_limiter,
    create_access_token,
    hash_password,
    hash_refresh_token,
    require_admin,
    verify_password,
)
from app.main import create_application
from app.models import Base, RefreshToken, User


def _build_test_database_url() -> str:
    parsed = urlparse(settings.DATABASE_URL)
    return urlunparse(parsed._replace(path="/finpilot_test_db"))


@pytest_asyncio.fixture
async def auth_db_engine() -> AsyncGenerator[AsyncEngine, None]:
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
    auth_db_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=auth_db_engine,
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

    # Ephemeral RBAC test route to verify require_admin without adding production admin APIs
    rbac_test_router = APIRouter()

    @rbac_test_router.get("/api/v1/_test/admin-only")
    async def _admin_only_probe(admin_user: User = Depends(require_admin)) -> dict[str, str]:
        return {"role": admin_user.role, "email": admin_user.email}

    test_app.include_router(rbac_test_router)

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


async def _register_user(
    client: httpx.AsyncClient,
    email: str = "alice@finpilot.ai",
    password: str = "FinPilot123!",
    full_name: str = "Alice Tester",
) -> httpx.Response:
    return await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "fullName": full_name,
        },
    )


def test_insecure_jwt_secret_rejected_outside_testing() -> None:
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="replace_with_a_strong_random_secret_key",
        )

    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="development",
            JWT_SECRET_KEY="too-short-secret",
        )

    testing_settings = Settings(
        APP_ENV="testing",
        JWT_SECRET_KEY="replace_with_a_strong_random_secret_key",
    )
    assert testing_settings.APP_ENV == "testing"


def test_scrypt_password_hash_compatibility() -> None:
    hashed = hash_password("SecurePass99")
    assert hashed.startswith("scrypt$")
    assert verify_password("SecurePass99", hashed) is True
    assert verify_password("WrongPass99", hashed) is False
    assert verify_password("SecurePass99", "malformed-hash") is False


@pytest.mark.asyncio
async def test_register_duplicate_validation_and_privilege_escalation(
    client: httpx.AsyncClient,
) -> None:
    # Successful registration
    res = await _register_user(client, email="  Alice@FinPilot.AI ", full_name="Alice One")
    assert res.status_code == 201
    body = res.json()
    assert body["user"]["email"] == "alice@finpilot.ai"
    assert body["user"]["role"] == "user"
    assert "hashedPassword" not in body["user"]
    assert "hashed_password" not in body["user"]
    assert body["accessToken"]
    assert body["refreshToken"]
    assert body["tokenType"] == "bearer"

    # Duplicate email rejection (normalized)
    dup = await _register_user(client, email="alice@finpilot.ai")
    assert dup.status_code == 409

    # Invalid email rejected
    bad_email = await _register_user(client, email="not-an-email")
    assert bad_email.status_code == 422

    # Weak passwords rejected
    weak_short = await _register_user(client, email="short@finpilot.ai", password="abc")
    assert weak_short.status_code == 422
    weak_nodigit = await _register_user(client, email="nodigit@finpilot.ai", password="OnlyLettersHere")
    assert weak_nodigit.status_code == 422

    # Admin privilege escalation attempt rejected
    escalation = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "attacker@finpilot.ai",
            "password": "StrongPassword1",
            "fullName": "Escalator",
            "role": "admin",
        },
    )
    assert escalation.status_code == 422


@pytest.mark.asyncio
async def test_login_generic_errors_and_token_validation(
    client: httpx.AsyncClient,
) -> None:
    await _register_user(client, email="bob@finpilot.ai", password="BobPassword1")

    # Wrong password & unknown email share generic error message
    wrong_pw = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@finpilot.ai", "password": "WrongPassword1"},
    )
    unknown_email = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@finpilot.ai", "password": "WrongPassword1"},
    )
    assert wrong_pw.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_pw.json()["error"]["message"] == unknown_email.json()["error"]["message"]

    # Successful login
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@finpilot.ai", "password": "BobPassword1"},
    )
    assert login_res.status_code == 200
    access_token = login_res.json()["accessToken"]
    user_id = uuid.UUID(login_res.json()["user"]["id"])

    # Protected /me succeeds with valid token
    me_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "bob@finpilot.ai"

    # Missing token returns 401
    no_auth = await client.get("/api/v1/auth/me")
    assert no_auth.status_code == 401

    # Malformed token returns 401
    bad_tok = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not.a.valid.jwt"},
    )
    assert bad_tok.status_code == 401

    # Expired token returns 401
    expired_token, _ = create_access_token(
        user_id=user_id,
        role="user",
        expires_delta=timedelta(seconds=-5),
    )
    exp_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert exp_res.status_code == 401


@pytest.mark.asyncio
async def test_profile_update_and_cross_user_isolation(
    client: httpx.AsyncClient,
) -> None:
    alice_res = await _register_user(client, email="alice.iso@finpilot.ai", full_name="Alice")
    bob_res = await _register_user(client, email="bob.iso@finpilot.ai", full_name="Bob")
    alice_token = alice_res.json()["accessToken"]
    alice_refresh = alice_res.json()["refreshToken"]
    bob_token = bob_res.json()["accessToken"]

    # Alice updates her profile
    patch_res = await client.patch(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"fullName": "Alice Updated", "planLabel": "Executive Plan"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["fullName"] == "Alice Updated"
    assert patch_res.json()["planLabel"] == "Executive Plan"

    # Role cannot be modified on profile update
    role_patch = await client.patch(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"role": "admin"},
    )
    assert role_patch.status_code == 422

    # Bob sees only Bob's profile and cannot revoke Alice's refresh session
    bob_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert bob_me.status_code == 200
    assert bob_me.json()["email"] == "bob.iso@finpilot.ai"

    cross_logout = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {bob_token}"},
        json={"refreshToken": alice_refresh},
    )
    assert cross_logout.status_code == 401


@pytest.mark.asyncio
async def test_refresh_token_rotation_reuse_detection_and_concurrency(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    reg = await _register_user(client, email="rotate@finpilot.ai")
    refresh_1 = reg.json()["refreshToken"]

    # Confirm only hashed refresh token is persisted in DB
    async with session_factory() as session:
        stored = await session.scalar(select(RefreshToken))
        assert stored is not None
        assert stored.token_hash == hash_refresh_token(refresh_1)
        assert stored.token_hash != refresh_1

    # Valid rotation produces refresh_2
    rot_res = await client.post("/api/v1/auth/refresh", json={"refreshToken": refresh_1})
    assert rot_res.status_code == 200
    refresh_2 = rot_res.json()["refreshToken"]
    assert refresh_2 != refresh_1

    # Replaying refresh_1 triggers reuse detection and revokes refresh_2 as well
    replay_res = await client.post("/api/v1/auth/refresh", json={"refreshToken": refresh_1})
    assert replay_res.status_code == 401

    compromised_child = await client.post("/api/v1/auth/refresh", json={"refreshToken": refresh_2})
    assert compromised_child.status_code == 401

    # Concurrent refresh race test: at most 1 succeeds
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "rotate@finpilot.ai", "password": "FinPilot123!"},
    )
    race_refresh = login_res.json()["refreshToken"]
    r1, r2 = await asyncio.gather(
        client.post("/api/v1/auth/refresh", json={"refreshToken": race_refresh}),
        client.post("/api/v1/auth/refresh", json={"refreshToken": race_refresh}),
    )
    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses == [200, 401]


@pytest.mark.asyncio
async def test_logout_and_password_change_revoke_sessions(
    client: httpx.AsyncClient,
) -> None:
    reg = await _register_user(client, email="pw@finpilot.ai", password="OldPassword1")
    access_token = reg.json()["accessToken"]
    refresh_1 = reg.json()["refreshToken"]

    # Wrong current password rejected
    bad_pw = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"currentPassword": "WrongPassword1", "newPassword": "NewPassword2"},
    )
    assert bad_pw.status_code == 401

    # Change password succeeds and revokes refresh_1
    chg_res = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"currentPassword": "OldPassword1", "newPassword": "NewPassword2"},
    )
    assert chg_res.status_code == 200

    revoked_refresh = await client.post("/api/v1/auth/refresh", json={"refreshToken": refresh_1})
    assert revoked_refresh.status_code == 401

    # Old password fails, new password succeeds
    old_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "pw@finpilot.ai", "password": "OldPassword1"},
    )
    assert old_login.status_code == 401

    new_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "pw@finpilot.ai", "password": "NewPassword2"},
    )
    assert new_login.status_code == 200
    new_access = new_login.json()["accessToken"]
    new_refresh = new_login.json()["refreshToken"]

    # Logout revokes new_refresh
    logout_res = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {new_access}"},
        json={"refreshToken": new_refresh},
    )
    assert logout_res.status_code == 200

    after_logout = await client.post("/api/v1/auth/refresh", json={"refreshToken": new_refresh})
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_inactive_user_and_rbac_require_admin(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    reg = await _register_user(client, email="rbac@finpilot.ai")
    user_token = reg.json()["accessToken"]
    user_refresh = reg.json()["refreshToken"]
    user_id = uuid.UUID(reg.json()["user"]["id"])

    # Unauthenticated access to admin route -> 401
    unauth_admin = await client.get("/api/v1/_test/admin-only")
    assert unauth_admin.status_code == 401

    # Standard user access to admin route -> 403
    forbidden_admin = await client.get(
        "/api/v1/_test/admin-only",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert forbidden_admin.status_code == 403

    # Promote user to admin in DB (only DB/admin action, never public register)
    async with session_factory() as session:
        await session.execute(update(User).where(User.id == user_id).values(role="admin"))
        await session.commit()

    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "rbac@finpilot.ai", "password": "FinPilot123!"},
    )
    admin_token = admin_login.json()["accessToken"]
    ok_admin = await client.get(
        "/api/v1/_test/admin-only",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert ok_admin.status_code == 200
    assert ok_admin.json()["role"] == "admin"

    # Deactivate user -> login, /me, and /refresh all blocked
    async with session_factory() as session:
        await session.execute(update(User).where(User.id == user_id).values(is_active=False))
        await session.commit()

    inactive_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert inactive_me.status_code == 403

    inactive_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "rbac@finpilot.ai", "password": "FinPilot123!"},
    )
    assert inactive_login.status_code == 403

    inactive_refresh = await client.post("/api/v1/auth/refresh", json={"refreshToken": user_refresh})
    assert inactive_refresh.status_code in (401, 403)


@pytest.mark.asyncio
async def test_auth_rate_limiting(client: httpx.AsyncClient) -> None:
    await _register_user(client, email="ratelimit@finpilot.ai")
    auth_rate_limiter.reset()

    for _ in range(settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS):
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": "ratelimit@finpilot.ai", "password": "WrongPassword1"},
        )
        assert res.status_code == 401

    throttled = await client.post(
        "/api/v1/auth/login",
        json={"email": "ratelimit@finpilot.ai", "password": "WrongPassword1"},
    )
    assert throttled.status_code == 429
    assert throttled.json()["error"]["code"] == "rate_limit_exceeded"


@pytest.mark.asyncio
async def test_httponly_refresh_cookie_session_flow(client: httpx.AsyncClient) -> None:
    """Verify login sets HttpOnly refresh cookie and refresh/logout work without JSON body."""
    reg = await _register_user(client, email="cookie@finpilot.ai")
    assert reg.status_code == 201
    cookie_val = reg.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert cookie_val
    set_cookie_header = reg.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie_header

    # Cookie-only refresh (no JSON body) rotates cookie and issues new access token
    rot = await client.post("/api/v1/auth/refresh")
    assert rot.status_code == 200
    new_access = rot.json()["accessToken"]
    rotated_cookie = rot.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert rotated_cookie
    assert rotated_cookie != cookie_val

    # Cookie-only logout revokes session and clears cookie
    out = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert out.status_code == 200

    after_out = await client.post("/api/v1/auth/refresh")
    assert after_out.status_code == 401
