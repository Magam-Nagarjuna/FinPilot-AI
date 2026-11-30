"""PostgreSQL integration tests for Phase 10 Predictive Analytics REST APIs, AI integration & caching."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlparse, urlunparse

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.agents.graph import close_all_checkpointer_pools
from app.agents.prompts import AgentActionPlanDraft, AgentActionStepDraft
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    agent_rate_limiter,
    analytics_rate_limiter,
    analytics_retrain_rate_limiter,
    auth_rate_limiter,
)
from app.main import create_application
from app.ml.model_manager import ml_model_manager
from app.models import Alert, Base, FinancialAccount, SavingsGoal, Transaction
from app.services.agent_service import get_agent_checkpoint_dsn, get_agent_session_factory
from app.services.financial_context_service import build_financial_context
from app.services.gemini_service import GeminiService, get_gemini_service


def _build_test_database_url() -> str:
    parsed = urlparse(settings.DATABASE_URL)
    return urlunparse(parsed._replace(path="/finpilot_test_db"))


class _StubGemini(GeminiService):
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def is_configured(self) -> bool:
        return True

    async def generate_structured_reply(self, *, system_instruction: str, user_payload: str, response_schema, history=(), model_name=None):
        self.calls.append({"payload": user_payload})
        return AgentActionPlanDraft(
            goal_title="ML-Informed Optimization Plan",
            timeframe="30 Days",
            summary="Plan informed by predicted recurring commitments and food spending caps.",
            identified_problems=["Elevated dining spend flagged."],
            expected_impact="Estimated monthly savings grounded in ML budget headroom.",
            steps=[
                AgentActionStepDraft(
                    title="Cap Monthly Dining",
                    description="Reduce Food & Dining spend by up to 20%.",
                    estimated_saving=1200.0,
                    category="Food & Dining",
                    action_type="set_budget_cap",
                    impact_badge="High",
                )
            ],
        )


@pytest_asyncio.fixture
async def phase10_engine() -> AsyncGenerator[AsyncEngine, None]:
    engine = create_async_engine(_build_test_database_url(), pool_pre_ping=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        close_all_checkpointer_pools()
        await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(
    phase10_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=phase10_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@pytest_asyncio.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    auth_rate_limiter.reset()
    agent_rate_limiter.reset()
    analytics_rate_limiter.reset()
    analytics_retrain_rate_limiter.reset()
    ml_model_manager.reset_all_caches()
    monkeypatch.setattr(settings, "ML_ARTIFACT_DIR", str(tmp_path))

    test_app = create_application()
    test_dsn = _build_test_database_url()
    stub_gemini = _StubGemini()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_agent_session_factory] = lambda: session_factory
    test_app.dependency_overrides[get_agent_checkpoint_dsn] = lambda: test_dsn
    test_app.dependency_overrides[get_gemini_service] = lambda: stub_gemini

    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client


async def _register(client: httpx.AsyncClient, email: str) -> tuple[dict[str, str], uuid.UUID]:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123", "fullName": "Analytics User"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return {"Authorization": f"Bearer {body['accessToken']}"}, uuid.UUID(body["user"]["id"])


async def _seed_user_in_db(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: uuid.UUID,
    *,
    tx_months: int = 7,
) -> uuid.UUID:
    async with session_factory() as db:
        acc = FinancialAccount(
            user_id=user_id,
            name="Primary Savings",
            account_type="bank",
            current_balance=Decimal("95000.00"),
        )
        goal = SavingsGoal(
            user_id=user_id,
            name="Reserve Goal",
            target_amount=Decimal("200000.00"),
            current_amount=Decimal("50000.00"),
            deadline=date.today() + timedelta(days=180),
            category="Emergency Reserve",
            monthly_contribution_target=Decimal("15000.00"),
        )
        db.add_all([acc, goal])
        await db.flush()

        today = date.today().replace(day=1)
        for m_back in range(tx_months - 1, -1, -1):
            tot_m = (today.year * 12 + (today.month - 1)) - m_back
            yr, mo = tot_m // 12, (tot_m % 12) + 1
            m_start = date(yr, mo, 1)

            db.add(
                Transaction(
                    user_id=user_id,
                    account_id=acc.id,
                    title="Monthly Salary",
                    category="Freelance / Income",
                    amount=Decimal("80000.00"),
                    type="income",
                    occurred_on=m_start + timedelta(days=1),
                )
            )
            db.add(
                Transaction(
                    user_id=user_id,
                    account_id=acc.id,
                    title="Fiber Internet Bill",
                    category="Utilities",
                    amount=Decimal("999.00"),
                    type="expense",
                    occurred_on=m_start + timedelta(days=6),
                )
            )
            for d_off in [3, 6, 9, 12, 15, 18, 21]:
                db.add(
                    Transaction(
                        user_id=user_id,
                        account_id=acc.id,
                        title="Restaurant Meal",
                        category="Food & Dining",
                        amount=Decimal("520.00"),
                        type="expense",
                        occurred_on=m_start + timedelta(days=d_off),
                    )
                )

        # Add one large anomaly in current month
        db.add(
            Transaction(
                user_id=user_id,
                account_id=acc.id,
                title="High Value Electronics Purchase",
                category="Shopping",
                amount=Decimal("42000.00"),
                type="expense",
                occurred_on=date.today(),
            )
        )
        await db.commit()
        return acc.id


@pytest.mark.asyncio
async def test_analytics_requires_auth_and_handles_empty_dataset(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/analytics/overview")).status_code == 401
    assert (await client.post("/api/v1/analytics/retrain")).status_code == 401

    headers, _ = await _register(client, "empty-ml@finpilot.ai")
    for path in [
        "/api/v1/analytics/overview?sync_alerts=false",
        "/api/v1/analytics/anomalies?sync_alerts=false",
        "/api/v1/analytics/expense-forecast",
        "/api/v1/analytics/recurring-expenses",
        "/api/v1/analytics/spending-patterns",
        "/api/v1/analytics/budget-recommendations",
        "/api/v1/analytics/goal-projections",
        "/api/v1/analytics/financial-health",
    ]:
        res = await client.get(path, headers=headers)
        assert res.status_code == 200, f"Failed on {path}: {res.text}"

    ov = (await client.get("/api/v1/analytics/overview?sync_alerts=false", headers=headers)).json()
    assert ov["anomalies"]["detectionMethod"] == "insufficient_data"
    assert ov["expenseForecast"]["method"] == "insufficient_data"
    assert ov["financialHealth"]["overallScore"] == 0
    assert ov["financialHealth"]["statusLabel"] == "Insufficient Data"


@pytest.mark.asyncio
async def test_analytics_endpoints_caching_invalidation_isolation_and_alert_dedupe(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    headers_a, user_a = await _register(client, "ml-usera@finpilot.ai")
    headers_b, _ = await _register(client, "ml-userb@finpilot.ai")

    acc_a_id = await _seed_user_in_db(session_factory, user_a, tx_months=7)

    # First call trains & caches Isolation Forest + runs all predictors + syncs alerts without dupes
    ov1 = (await client.get("/api/v1/analytics/overview", headers=headers_a)).json()
    assert ov1["anomalies"]["detectionMethod"] == "isolation_forest"
    assert ov1["anomalies"]["sufficientData"] is True
    assert ov1["expenseForecast"]["method"] == "linear_regression_with_seasonal_baseline"
    assert ov1["expenseForecast"]["sufficientData"] is True
    assert ov1["spendingPatterns"]["method"] == "kmeans_clustering"
    assert ov1["financialHealth"]["overallScore"] > 0
    assert len(ov1["goalProjections"]["projections"]) == 1

    # Verify Smart Alerts created once and not duplicated on repeat overview call
    async with session_factory() as db:
        alerts_cnt_1 = int(
            await db.scalar(select(func.count(Alert.id)).where(Alert.user_id == user_a)) or 0
        )
    await client.get("/api/v1/analytics/overview", headers=headers_a)
    async with session_factory() as db:
        alerts_cnt_2 = int(
            await db.scalar(select(func.count(Alert.id)).where(Alert.user_id == user_a)) or 0
        )
    assert alerts_cnt_1 == alerts_cnt_2

    # User B remains completely isolated with zero ML data
    ov_b = (await client.get("/api/v1/analytics/overview?sync_alerts=false", headers=headers_b)).json()
    assert ov_b["anomalies"]["analyzedTransactionCount"] == 0
    assert ov_b["financialHealth"]["overallScore"] == 0

    # Individual endpoints succeed for User A
    for path in [
        "/api/v1/analytics/anomalies?sync_alerts=false",
        "/api/v1/analytics/expense-forecast?months=3",
        "/api/v1/analytics/recurring-expenses",
        "/api/v1/analytics/spending-patterns",
        "/api/v1/analytics/budget-recommendations",
        "/api/v1/analytics/goal-projections",
        "/api/v1/analytics/financial-health",
    ]:
        r = await client.get(path, headers=headers_a)
        assert r.status_code == 200, f"Endpoint {path} failed: {r.text}"

    # Explicit retrain endpoint works cleanly
    retrain_res = await client.post("/api/v1/analytics/retrain", headers=headers_a)
    assert retrain_res.status_code == 200
    assert len(retrain_res.json()["models"]) == 3

    # Creating a transaction invalidates cached model; next overview reports invalidated=True
    tx_res = await client.post(
        "/api/v1/transactions",
        headers=headers_a,
        json={
            "accountId": str(acc_a_id),
            "title": "New Grocery Run",
            "category": "Food & Dining",
            "amount": "650.00",
            "type": "expense",
            "occurredOn": date.today().isoformat(),
            "status": "completed",
        },
    )
    assert tx_res.status_code == 201
    ov_after_tx = (
        await client.get("/api/v1/analytics/overview?sync_alerts=false", headers=headers_a)
    ).json()
    iforest_meta = next(m for m in ov_after_tx["models"] if m["modelName"] == "isolation_forest")
    assert iforest_meta["invalidated"] is True
    assert iforest_meta["cacheHit"] is False


@pytest.mark.asyncio
async def test_copilot_context_and_langgraph_agent_integrate_ml_insights(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    headers, user_id = await _register(client, "ml-ai-bridge@finpilot.ai")
    await _seed_user_in_db(session_factory, user_id, tx_months=7)

    # 1. Gemini Copilot financial_context includes mlInsights without leaking user PII/IDs
    async with session_factory() as db:
        snap = await build_financial_context(db, user_id)
    assert "mlInsights" in snap.context_json
    assert "isolation_forest" in snap.context_json
    assert "ml-ai-bridge@finpilot.ai" not in snap.context_json
    assert str(user_id) not in snap.context_json

    # 2. LangGraph Action Agent tools retrieve ML insights into analysis & wait for approval
    run_res = await client.post(
        "/api/v1/agent/runs",
        headers=headers,
        json={"objective": "Optimize my monthly budget based on forecasts and anomalies."},
    )
    assert run_res.status_code == 201, run_res.text
    run_body = run_res.json()
    assert run_body["status"] == "awaiting_approval"
    analysis = run_body["stateSnapshot"]["analysis"]
    assert analysis["financialHealthScore"] > 0
    assert Decimal(str(analysis["nextMonthExpenseForecast"])) > Decimal("0.00")


@pytest.mark.asyncio
async def test_analytics_rate_limit(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analytics_retrain_rate_limiter.reset()
    monkeypatch.setattr(settings, "ANALYTICS_RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "ANALYTICS_RETRAIN_MAX_REQUESTS", 1)

    headers, _ = await _register(client, "ml-rl@finpilot.ai")
    r1 = await client.post("/api/v1/analytics/retrain", headers=headers)
    r2 = await client.post("/api/v1/analytics/retrain", headers=headers)
    assert r1.status_code == 200
    assert r2.status_code == 429
    assert r2.json()["error"]["code"] == "rate_limit_exceeded"
