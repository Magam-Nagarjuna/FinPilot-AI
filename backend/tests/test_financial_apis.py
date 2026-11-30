"""Comprehensive PostgreSQL integration tests for Phase 6 financial REST APIs."""

from __future__ import annotations

import asyncio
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

from app.core.config import settings
from app.core.database import get_db
from app.core.security import auth_rate_limiter
from app.main import create_application
from app.models import ActionPlan, ActionPlanStep, AuditLog, Base, FinancialAccount, Transaction


def _build_test_database_url() -> str:
    parsed = urlparse(settings.DATABASE_URL)
    return urlunparse(parsed._replace(path="/finpilot_test_db"))


@pytest_asyncio.fixture
async def phase6_engine() -> AsyncGenerator[AsyncEngine, None]:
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
    phase6_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=phase6_engine,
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


async def _register_and_headers(
    client: httpx.AsyncClient,
    email: str,
    full_name: str = "FinPilot User",
) -> tuple[uuid.UUID, dict[str, str]]:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword1", "fullName": full_name},
    )
    assert res.status_code == 201
    data = res.json()
    return uuid.UUID(data["user"]["id"]), {"Authorization": f"Bearer {data['accessToken']}"}


@pytest.mark.asyncio
async def test_financial_accounts_crud_and_history_protection(
    client: httpx.AsyncClient,
) -> None:
    _, headers = await _register_and_headers(client, "acc@finpilot.ai")

    # Create two accounts
    res_a = await client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "HDFC Bank", "accountType": "bank", "currentBalance": "10000.00"},
    )
    assert res_a.status_code == 201
    acc_a_id = res_a.json()["id"]

    res_b = await client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "Cash Wallet", "accountType": "cash", "currentBalance": "500.00"},
    )
    assert res_b.status_code == 201
    acc_b_id = res_b.json()["id"]

    # Duplicate account name rejected
    dup = await client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "HDFC Bank", "accountType": "bank", "currentBalance": "0.00"},
    )
    assert dup.status_code == 409

    # Balance modification via PATCH rejected
    bad_patch = await client.patch(
        f"/api/v1/accounts/{acc_a_id}",
        headers=headers,
        json={"currentBalance": "999999.00"},
    )
    assert bad_patch.status_code == 422

    # Metadata update succeeds
    patch_ok = await client.patch(
        f"/api/v1/accounts/{acc_a_id}",
        headers=headers,
        json={"name": "HDFC Primary", "accountType": "savings"},
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["name"] == "HDFC Primary"
    assert patch_ok.json()["currentBalance"] == "10000.00"

    # Record transaction on acc_a -> deletion of acc_a must be blocked
    tx = await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc_a_id,
            "title": "Metro Recharge",
            "category": "Transport",
            "amount": "200.00",
            "type": "expense",
            "occurredOn": date.today().isoformat(),
        },
    )
    assert tx.status_code == 201

    del_with_history = await client.delete(f"/api/v1/accounts/{acc_a_id}", headers=headers)
    assert del_with_history.status_code == 409

    # Unused account acc_b can be deleted
    del_unused = await client.delete(f"/api/v1/accounts/{acc_b_id}", headers=headers)
    assert del_unused.status_code == 204


@pytest.mark.asyncio
async def test_transactions_crud_reconciliation_filtering_pagination_and_precision(
    client: httpx.AsyncClient,
) -> None:
    _, headers = await _register_and_headers(client, "tx@finpilot.ai")

    acc1 = (
        await client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Bank A", "accountType": "bank", "currentBalance": "1000.33"},
        )
    ).json()
    acc2 = (
        await client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Bank B", "accountType": "upi", "currentBalance": "5000.00"},
        )
    ).json()

    today = date.today()
    # Exact Decimal precision check: 1000.33 - 0.10 - 0.20 = 1000.03
    t1 = await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc1["id"],
            "title": "Coffee 1",
            "category": "Food & Dining",
            "amount": "0.10",
            "type": "expense",
            "occurredOn": today.isoformat(),
        },
    )
    assert t1.status_code == 201
    t2 = await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc1["id"],
            "title": "Coffee 2",
            "category": "Food & Dining",
            "amount": "0.20",
            "type": "expense",
            "occurredOn": (today - timedelta(days=1)).isoformat(),
        },
    )
    assert t2.status_code == 201

    acc1_after = (await client.get(f"/api/v1/accounts/{acc1['id']}", headers=headers)).json()
    assert acc1_after["currentBalance"] == "1000.03"

    # Overdraft rejected & rolled back cleanly
    overdraft = await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc1["id"],
            "title": "Too Expensive",
            "category": "Shopping",
            "amount": "2000.00",
            "type": "expense",
            "occurredOn": today.isoformat(),
        },
    )
    assert overdraft.status_code == 409
    acc1_unchanged = (await client.get(f"/api/v1/accounts/{acc1['id']}", headers=headers)).json()
    assert acc1_unchanged["currentBalance"] == "1000.03"

    # Anomaly rule & income transaction
    anom_tx = await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc2["id"],
            "title": "Swiggy Gourmet Feast",
            "category": "Food & Dining",
            "amount": "1500.00",
            "type": "expense",
            "occurredOn": today.isoformat(),
        },
    )
    assert anom_tx.status_code == 201
    assert anom_tx.json()["isAnomaly"] is True

    inc_tx = await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc2["id"],
            "title": "Freelance Payout",
            "category": "Freelance / Income",
            "amount": "10000.00",
            "type": "income",
            "occurredOn": today.isoformat(),
        },
    )
    assert inc_tx.status_code == 201

    # Update anomaly tx: move from acc2 to acc1 and reduce amount to 100.00
    patch_tx = await client.patch(
        f"/api/v1/transactions/{anom_tx.json()['id']}",
        headers=headers,
        json={"accountId": acc1["id"], "amount": "100.00"},
    )
    assert patch_tx.status_code == 200
    assert patch_tx.json()["isAnomaly"] is False

    acc1_recon = (await client.get(f"/api/v1/accounts/{acc1['id']}", headers=headers)).json()
    acc2_recon = (await client.get(f"/api/v1/accounts/{acc2['id']}", headers=headers)).json()
    assert acc1_recon["currentBalance"] == "900.03"  # 1000.03 - 100.00
    assert acc2_recon["currentBalance"] == "15000.00"  # 5000 - 1500 + 1500 + 10000

    # Delete patched tx -> acc1 restored to 1000.03
    del_tx = await client.delete(
        f"/api/v1/transactions/{anom_tx.json()['id']}",
        headers=headers,
    )
    assert del_tx.status_code == 204
    acc1_restored = (await client.get(f"/api/v1/accounts/{acc1['id']}", headers=headers)).json()
    assert acc1_restored["currentBalance"] == "1000.03"

    # Filtering & pagination
    filtered = await client.get(
        "/api/v1/transactions",
        headers=headers,
        params={"search": "Coffee", "limit": 1, "offset": 0, "sort_by": "amount", "sort_order": "desc"},
    )
    assert filtered.status_code == 200
    fdata = filtered.json()
    assert fdata["total"] == 2
    assert len(fdata["items"]) == 1
    assert fdata["items"][0]["title"] == "Coffee 2"


@pytest.mark.asyncio
async def test_dashboard_empty_and_populated_accuracy(
    client: httpx.AsyncClient,
) -> None:
    _, headers = await _register_and_headers(client, "dash@finpilot.ai")

    # Empty financial dataset -> safe zero division & valid structure
    empty_summary = await client.get("/api/v1/dashboard/summary", headers=headers)
    assert empty_summary.status_code == 200
    es = empty_summary.json()
    assert Decimal(es["totalBalance"]) == Decimal("0.00")
    assert Decimal(es["monthlyIncome"]) == Decimal("0.00")
    assert Decimal(es["monthlyExpenses"]) == Decimal("0.00")
    assert es["savingsRate"] == 0
    assert es["emergencyReserveDays"] == 0
    assert len(es["cashflowHistory"]) == 6
    assert es["spendingCategories"] == []

    # Populate account, income, ordinary expense, and goal transfer
    acc = (
        await client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Main", "accountType": "bank", "currentBalance": "20000.00"},
        )
    ).json()
    today_iso = date.today().isoformat()
    await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc["id"],
            "title": "Salary",
            "category": "Freelance / Income",
            "amount": "50000.00",
            "type": "income",
            "occurredOn": today_iso,
        },
    )
    await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc["id"],
            "title": "Rent",
            "category": "Housing & Rent",
            "amount": "15000.00",
            "type": "expense",
            "occurredOn": today_iso,
        },
    )
    goal = (
        await client.post(
            "/api/v1/goals",
            headers=headers,
            json={
                "name": "Emergency Vault",
                "targetAmount": "30000.00",
                "deadline": (date.today() + timedelta(days=30)).isoformat(),
                "monthlyContributionTarget": "5000.00",
            },
        )
    ).json()
    # Internal goal transfer (₹10,000) must NOT count as ordinary spending
    await client.post(
        f"/api/v1/goals/{goal['id']}/contribute",
        headers=headers,
        json={"accountId": acc["id"], "amount": "10000.00"},
    )

    summary = (await client.get("/api/v1/dashboard/summary", headers=headers)).json()
    assert Decimal(summary["totalBalance"]) == Decimal("45000.00")  # 20k + 50k - 15k - 10k
    assert Decimal(summary["monthlyIncome"]) == Decimal("50000.00")
    assert Decimal(summary["monthlyExpenses"]) == Decimal("15000.00")
    assert Decimal(summary["monthlySavings"]) == Decimal("35000.00")
    assert summary["savingsRate"] == 70
    assert summary["emergencyReserveDays"] == 90  # 45000 / (15000/30) = 90 days
    assert len(summary["spendingCategories"]) == 1
    assert summary["spendingCategories"][0]["category"] == "Housing & Rent"

    cats = (await client.get("/api/v1/dashboard/categories", headers=headers)).json()
    assert len(cats) == 1
    assert Decimal(cats[0]["amount"]) == Decimal("15000.00")

    cashflow = (await client.get("/api/v1/dashboard/cashflow", headers=headers)).json()
    assert len(cashflow) == 6
    assert Decimal(cashflow[-1]["expense"]) == Decimal("15000.00")


@pytest.mark.asyncio
async def test_goals_atomic_contributions_concurrency_and_protection(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, headers = await _register_and_headers(client, "goals@finpilot.ai")
    acc = (
        await client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Goal Source", "accountType": "bank", "currentBalance": "10000.00"},
        )
    ).json()

    goal = (
        await client.post(
            "/api/v1/goals",
            headers=headers,
            json={
                "name": "Laptop Fund",
                "targetAmount": "15000.00",
                "deadline": (date.today() + timedelta(days=5)).isoformat(),
                "monthlyContributionTarget": "5000.00",
            },
        )
    ).json()
    empty_goal = (
        await client.post(
            "/api/v1/goals",
            headers=headers,
            json={
                "name": "Disposable Goal",
                "targetAmount": "5000.00",
                "deadline": (date.today() + timedelta(days=40)).isoformat(),
            },
        )
    ).json()

    # Duplicate idempotency key rejected
    idem = await client.post(
        f"/api/v1/goals/{goal['id']}/contribute",
        headers={**headers, "Idempotency-Key": "contrib-key-1"},
        json={"accountId": acc["id"], "amount": "2000.00", "note": "First deposit"},
    )
    assert idem.status_code == 201
    ledger_tx_id = idem.json()["transaction"]["id"]

    dup = await client.post(
        f"/api/v1/goals/{goal['id']}/contribute",
        headers={**headers, "Idempotency-Key": "contrib-key-1"},
        json={"accountId": acc["id"], "amount": "2000.00"},
    )
    assert dup.status_code == 409

    # Linked ledger transaction protected from independent PATCH / DELETE
    protect_patch = await client.patch(
        f"/api/v1/transactions/{ledger_tx_id}",
        headers=headers,
        json={"amount": "100.00"},
    )
    assert protect_patch.status_code == 409
    protect_del = await client.delete(
        f"/api/v1/transactions/{ledger_tx_id}",
        headers=headers,
    )
    assert protect_del.status_code == 409

    # Remaining balance is 8000.00; two concurrent 6000.00 contributions -> only 1 succeeds
    c1, c2 = await asyncio.gather(
        client.post(
            f"/api/v1/goals/{goal['id']}/contribute",
            headers=headers,
            json={"accountId": acc["id"], "amount": "6000.00"},
        ),
        client.post(
            f"/api/v1/goals/{goal['id']}/contribute",
            headers=headers,
            json={"accountId": acc["id"], "amount": "6000.00"},
        ),
    )
    assert sorted([c1.status_code, c2.status_code]) == [201, 409]

    acc_after = (await client.get(f"/api/v1/accounts/{acc['id']}", headers=headers)).json()
    goal_after = (await client.get(f"/api/v1/goals/{goal['id']}", headers=headers)).json()
    assert Decimal(acc_after["currentBalance"]) == Decimal("2000.00")
    assert Decimal(goal_after["currentAmount"]) == Decimal("8000.00")

    # Contribution history
    contribs = (await client.get(f"/api/v1/goals/{goal['id']}/contributions", headers=headers)).json()
    assert len(contribs) == 2

    # Funded goal cannot be deleted; unfunded goal can
    del_funded = await client.delete(f"/api/v1/goals/{goal['id']}", headers=headers)
    assert del_funded.status_code == 409
    del_unfunded = await client.delete(f"/api/v1/goals/{empty_goal['id']}", headers=headers)
    assert del_unfunded.status_code == 204

    # Verify rollback integrity: failed overdraft leaves transaction count unchanged
    async with session_factory() as session:
        tx_count_before = await session.scalar(select(func.count()).select_from(Transaction))
    overdraft_contrib = await client.post(
        f"/api/v1/goals/{goal['id']}/contribute",
        headers=headers,
        json={"accountId": acc["id"], "amount": "5000.00"},
    )
    assert overdraft_contrib.status_code == 409
    async with session_factory() as session:
        tx_count_after = await session.scalar(select(func.count()).select_from(Transaction))
    assert tx_count_after == tx_count_before


@pytest.mark.asyncio
async def test_alerts_generation_deduplication_and_read_status(
    client: httpx.AsyncClient,
) -> None:
    _, headers = await _register_and_headers(client, "alerts@finpilot.ai")
    acc = (
        await client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Low Bal Bank", "accountType": "bank", "currentBalance": "2500.00"},
        )
    ).json()

    # Anomaly expense dropping balance below 2000 -> creates anomaly alert + low balance alert
    tx = await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc["id"],
            "title": "Luxury Dinner",
            "category": "Food & Dining",
            "amount": "1500.00",
            "type": "expense",
            "occurredOn": date.today().isoformat(),
        },
    )
    assert tx.status_code == 201

    # Second normal expense while still below 2000 -> low balance alert must NOT duplicate
    await client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "accountId": acc["id"],
            "title": "Bus Ticket",
            "category": "Transport",
            "amount": "100.00",
            "type": "expense",
            "occurredOn": date.today().isoformat(),
        },
    )

    # Goal due soon + completion alert
    goal = (
        await client.post(
            "/api/v1/goals",
            headers=headers,
            json={
                "name": "Quick Cert",
                "targetAmount": "500.00",
                "deadline": (date.today() + timedelta(days=3)).isoformat(),
            },
        )
    ).json()
    await client.post(
        f"/api/v1/goals/{goal['id']}/contribute",
        headers=headers,
        json={"accountId": acc["id"], "amount": "500.00"},
    )

    alerts = (await client.get("/api/v1/alerts", headers=headers)).json()
    low_bal_alerts = [a for a in alerts if a["title"].startswith("Low Account Balance:")]
    assert len(low_bal_alerts) == 1
    assert any(a["title"].startswith("Unusual Transaction:") for a in alerts)
    assert any(a["title"].startswith("Goal Achieved:") for a in alerts)

    unread = (await client.get("/api/v1/alerts/unread-count", headers=headers)).json()
    assert unread["unreadCount"] == len(alerts)

    # Mark one alert read
    first_id = alerts[0]["id"]
    mark_one = await client.patch(f"/api/v1/alerts/{first_id}/read", headers=headers)
    assert mark_one.status_code == 200
    assert mark_one.json()["isRead"] is True

    # Mark remaining alerts read
    mark_all = await client.post("/api/v1/alerts/read-all", headers=headers)
    assert mark_all.status_code == 200
    assert mark_all.json()["markedCount"] == len(alerts) - 1

    unread_after = (await client.get("/api/v1/alerts/unread-count", headers=headers)).json()
    assert unread_after["unreadCount"] == 0


@pytest.mark.asyncio
async def test_action_plans_hitl_execution_dismissal_and_isolation(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user_a_id, headers_a = await _register_and_headers(client, "plana@finpilot.ai")
    _, headers_b = await _register_and_headers(client, "planb@finpilot.ai")

    # Seed an ActionPlan with 2 steps for User A
    async with session_factory() as session:
        acc_a = FinancialAccount(
            user_id=user_a_id,
            name="Plan Bank",
            account_type="bank",
            current_balance=Decimal("10000.00"),
        )
        plan = ActionPlan(
            user_id=user_a_id,
            goal_title="Save ₹3,000",
            target_savings=Decimal("3000.00"),
            timeframe="30 Days",
            summary="Test plan",
            status="active",
        )
        step1 = ActionPlanStep(
            plan=plan,
            step_order=1,
            title="Freeze Streaming",
            description="Manual provider cancellation",
            estimated_saving=Decimal("649.00"),
            category="Entertainment",
            status="pending",
            action_type="freeze_subscription",
            impact_badge="Quick Win",
        )
        step2 = ActionPlanStep(
            plan=plan,
            step_order=2,
            title="Set Dining Cap",
            description="Behavioral cap",
            estimated_saving=Decimal("2351.00"),
            category="Food & Dining",
            status="pending",
            action_type="set_budget_cap",
            impact_badge="High",
        )
        session.add_all([acc_a, plan, step1, step2])
        await session.commit()
        plan_id = str(plan.id)
        step1_id = str(step1.id)
        step2_id = str(step2.id)
        acc_a_id = str(acc_a.id)

    # Cross-user access prevention
    assert (await client.get(f"/api/v1/action-plans/{plan_id}", headers=headers_b)).status_code == 404
    assert (
        await client.post(
            f"/api/v1/action-plans/{plan_id}/steps/{step1_id}/execute",
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.get(f"/api/v1/accounts/{acc_a_id}", headers=headers_b)).status_code == 404

    # Concurrent HITL execution on step1: at most one succeeds; manual_action_required & realizedSaving=0.00
    r1, r2 = await asyncio.gather(
        client.post(f"/api/v1/action-plans/{plan_id}/steps/{step1_id}/execute", headers=headers_a),
        client.post(f"/api/v1/action-plans/{plan_id}/steps/{step1_id}/execute", headers=headers_a),
    )
    assert sorted([r1.status_code, r2.status_code]) == [200, 409]
    ok_body = r1.json() if r1.status_code == 200 else r2.json()
    assert ok_body["manualActionRequired"] is True
    assert ok_body["executionMode"] == "manual_action_required"
    assert Decimal(ok_body["realizedSaving"]) == Decimal("0.00")
    assert Decimal(ok_body["estimatedSaving"]) == Decimal("649.00")
    assert ok_body["planStatus"] == "in_progress"

    # Account balance untouched by HITL execution
    acc_after = (await client.get(f"/api/v1/accounts/{acc_a_id}", headers=headers_a)).json()
    assert Decimal(acc_after["currentBalance"]) == Decimal("10000.00")

    # Dismissing already-executed step1 fails; dismissing step2 completes plan
    assert (
        await client.post(
            f"/api/v1/action-plans/{plan_id}/steps/{step1_id}/dismiss",
            headers=headers_a,
        )
    ).status_code == 409

    dismiss_res = await client.post(
        f"/api/v1/action-plans/{plan_id}/steps/{step2_id}/dismiss",
        headers=headers_a,
    )
    assert dismiss_res.status_code == 200
    assert dismiss_res.json()["status"] == "completed"

    # Executing dismissed step2 fails
    assert (
        await client.post(
            f"/api/v1/action-plans/{plan_id}/steps/{step2_id}/execute",
            headers=headers_a,
        )
    ).status_code == 409

    # Audit log recorded for execution & dismissal
    async with session_factory() as session:
        exec_logs = await session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.event_type == "action_step_executed")
        )
        assert exec_logs == 1
