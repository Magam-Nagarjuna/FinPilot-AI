"""Tests for root, liveness, readiness, and error handling endpoints."""

from collections.abc import AsyncGenerator

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.database import get_db
from app.main import app


class _HealthyAsyncSession:
    async def execute(self, _statement: object) -> int:
        return 1


class _FailingAsyncSession:
    async def execute(self, _statement: object) -> None:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


def test_root_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "FinPilot AI"
    assert data["version"] == "1.0.0"
    assert data["status"] == "ok"
    assert data["docs"] == "/docs"
    assert data["api_v1"] == "/api/v1"


def test_liveness_without_database() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "alive"
    assert data["service"] == "FinPilot AI"
    assert data["version"] == "1.0.0"


def test_readiness_success() -> None:
    async def override_get_db() -> AsyncGenerator[_HealthyAsyncSession, None]:
        yield _HealthyAsyncSession()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/health/ready")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["database"] == "connected"


def test_readiness_failure_returns_503() -> None:
    async def override_get_db() -> AsyncGenerator[_FailingAsyncSession, None]:
        yield _FailingAsyncSession()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/health/ready")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "unavailable"
    assert data["database"] == "disconnected"


def test_not_found_uses_centralized_exception_handler() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/nonexistent-endpoint")

    assert response.status_code == 404
    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "http_error"
