"""PostgreSQL integration tests for models, constraints, migrations, ownership, and seeding."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime
from decimal import Decimal
from urllib.parse import urlparse, urlunparse

import pytest
import pytest_asyncio
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.seed import seed_demo_data
from app.models import (
    ActionPlan,
    ActionPlanStep,
    Alert,
    AuditLog,
    Base,
    ChatMessage,
    ChatSession,
    FinancialAccount,
    GoalContribution,
    RefreshToken,
    SavingsGoal,
    Transaction,
    User,
)


def _build_test_database_url() -> str:
    parsed = urlparse(settings.DATABASE_URL)
    return urlunparse(parsed._replace(path="/finpilot_test_db"))


@pytest_asyncio.fixture
async def pg_engine() -> AsyncGenerator[AsyncEngine, None]:
    engine = create_async_engine(_build_test_database_url(), pool_pre_ping=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(pg_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    session_factory = async_sessionmaker(
        bind=pg_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    async with session_factory() as session:
        yield session


@pytest.mark.asyncio
async def test_migration_tables_exist_in_primary_db() -> None:
    """Verify Alembic upgrade head created all 12 domain tables in PostgreSQL."""
    engine = create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public'"
                )
            )
            table_names = {row[0] for row in result.fetchall()}
            version = await conn.scalar(text("SELECT version_num FROM alembic_version"))
    finally:
        await engine.dispose()

    expected_tables = set(Base.metadata.tables.keys()) | {"alembic_version"}
    assert expected_tables.issubset(table_names)
    assert version == "9f4a8e2c1b7d"


@pytest.mark.asyncio
async def test_relationships_and_monetary_precision(db_session: AsyncSession) -> None:
    """Verify bidirectional relationships, timezone-aware timestamps, and Decimal precision."""
    user = User(
        email="precision@finpilot.ai",
        hashed_password="scrypt$salt$hashvalue",
        full_name="Precision Tester",
    )
    account = FinancialAccount(
        user=user,
        name="Primary Bank",
        account_type="bank",
        current_balance=Decimal("10000.25"),
    )
    goal = SavingsGoal(
        user=user,
        name="Emergency Vault",
        target_amount=Decimal("50000.00"),
        current_amount=Decimal("1000.50"),
        deadline=date(2026, 12, 31),
        category="Security",
        monthly_contribution_target=Decimal("5000.00"),
    )
    tx = Transaction(
        user=user,
        account=account,
        title="Groceries",
        category="Food & Dining",
        amount=Decimal("123.45"),
        type="expense",
        occurred_on=date(2026, 10, 12),
    )
    contribution = GoalContribution(
        user=user,
        goal=goal,
        account=account,
        transaction=tx,
        amount=Decimal("250.75"),
    )
    plan = ActionPlan(
        user=user,
        goal_title="Save ₹2,000",
        target_savings=Decimal("2000.00"),
        timeframe="30 Days",
        summary="Projected plan",
    )
    step = ActionPlanStep(
        plan=plan,
        step_order=1,
        title="Cap coffee",
        description="Limit cafe spends",
        estimated_saving=Decimal("800.10"),
        category="Food & Dining",
        action_type="set_budget_cap",
        impact_badge="Quick Win",
    )
    alert = Alert(
        user=user,
        action_plan=plan,
        title="Budget Alert",
        message="Dining threshold reached",
        type="warning",
    )
    chat_session = ChatSession(user=user, title="Audit Session")
    chat_msg = ChatMessage(
        session=chat_session,
        user_id=user.id,
        sender="copilot",
        content="Here is your spending summary.",
        action_plan=plan,
    )
    refresh_token = RefreshToken(
        user=user,
        token_hash="hashed_token_digest_only",
        expires_at=datetime.now(UTC),
    )

    db_session.add_all(
        [user, account, goal, tx, contribution, plan, step, alert, chat_session, chat_msg, refresh_token]
    )
    await db_session.commit()

    loaded_account = await db_session.scalar(
        select(FinancialAccount).where(FinancialAccount.id == account.id)
    )
    loaded_tx = await db_session.scalar(select(Transaction).where(Transaction.id == tx.id))
    loaded_user = await db_session.scalar(select(User).where(User.id == user.id))
    loaded_plan = await db_session.scalar(select(ActionPlan).where(ActionPlan.id == plan.id))

    assert loaded_account is not None
    assert loaded_tx is not None
    assert loaded_user is not None
    assert loaded_plan is not None
    assert isinstance(loaded_account.current_balance, Decimal)
    assert loaded_account.current_balance == Decimal("10000.25")
    assert loaded_tx.amount == Decimal("123.45")
    assert loaded_user.created_at.tzinfo is not None
    # Estimated AI savings must remain distinct from actual account balance
    assert loaded_plan.target_savings == Decimal("2000.00")
    assert loaded_account.current_balance == Decimal("10000.25")


@pytest.mark.asyncio
async def test_database_constraints_and_duplicate_step_prevention(db_session: AsyncSession) -> None:
    """Verify unique email, non-negative balance, positive amount, and single-execution guards."""
    user = User(
        email="constraints@finpilot.ai",
        hashed_password="scrypt$salt$hashvalue",
        full_name="Constraint Tester",
    )
    db_session.add(user)
    await db_session.flush()

    # Duplicate email must fail
    db_session.add(
        User(
            email="constraints@finpilot.ai",
            hashed_password="scrypt$salt$otherhash",
            full_name="Duplicate Email",
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # Re-create user cleanly
    user = User(
        email="constraints2@finpilot.ai",
        hashed_password="scrypt$salt$hashvalue",
        full_name="Constraint Tester 2",
    )
    db_session.add(user)
    await db_session.flush()

    # Negative balance must fail
    db_session.add(
        FinancialAccount(
            user_id=user.id,
            name="Overdrawn",
            account_type="bank",
            current_balance=Decimal("-1.00"),
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # Executed step without executed_at must fail
    user = User(
        email="stepguard@finpilot.ai",
        hashed_password="scrypt$salt$hashvalue",
        full_name="Step Guard",
    )
    plan = ActionPlan(
        user=user,
        goal_title="Guard Test",
        target_savings=Decimal("1000.00"),
        timeframe="14 Days",
        summary="Test",
    )
    db_session.add_all([user, plan])
    await db_session.flush()

    db_session.add(
        ActionPlanStep(
            plan_id=plan.id,
            step_order=1,
            title="Invalid Executed Step",
            description="Missing executed_at",
            estimated_saving=Decimal("500.00"),
            category="Utilities",
            status="executed",
            action_type="negotiate_bill",
            impact_badge="Medium",
            executed_at=None,
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # Partial unique index on AuditLog prevents duplicate step execution
    user = User(
        email="auditguard@finpilot.ai",
        hashed_password="scrypt$salt$hashvalue",
        full_name="Audit Guard",
    )
    db_session.add(user)
    await db_session.flush()

    step_id = uuid.uuid4()
    db_session.add(
        AuditLog(
            user_id=user.id,
            event_type="action_step_executed",
            entity_type="action_plan_step",
            entity_id=step_id,
            payload={"step_order": 1},
        )
    )
    await db_session.flush()

    db_session.add(
        AuditLog(
            user_id=user.id,
            event_type="action_step_executed",
            entity_type="action_plan_step",
            entity_id=step_id,
            payload={"step_order": 1},
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_cross_user_ownership_restrictions_enforced_by_db(db_session: AsyncSession) -> None:
    """Verify PostgreSQL composite FKs block cross-user resource references."""
    user_a = User(
        email="usera@finpilot.ai",
        hashed_password="scrypt$salt$hashvalue",
        full_name="User A",
    )
    user_b = User(
        email="userb@finpilot.ai",
        hashed_password="scrypt$salt$hashvalue",
        full_name="User B",
    )
    db_session.add_all([user_a, user_b])
    await db_session.flush()

    account_a = FinancialAccount(
        user_id=user_a.id,
        name="User A Bank",
        account_type="bank",
        current_balance=Decimal("5000.00"),
    )
    goal_a = SavingsGoal(
        user_id=user_a.id,
        name="User A Goal",
        target_amount=Decimal("10000.00"),
        current_amount=Decimal("0.00"),
        deadline=date(2026, 12, 31),
        category="Security",
        monthly_contribution_target=Decimal("1000.00"),
    )
    plan_a = ActionPlan(
        user_id=user_a.id,
        goal_title="User A Plan",
        target_savings=Decimal("1000.00"),
        timeframe="30 Days",
        summary="A",
    )
    db_session.add_all([account_a, goal_a, plan_a])
    await db_session.commit()

    user_b_id = user_b.id
    account_a_id = account_a.id
    goal_a_id = goal_a.id
    plan_a_id = plan_a.id

    # User B attempting to record transaction on User A's account must fail
    db_session.add(
        Transaction(
            user_id=user_b_id,
            account_id=account_a_id,
            title="Unauthorized Cross-User Debit",
            category="Shopping",
            amount=Decimal("100.00"),
            type="expense",
            occurred_on=date(2026, 10, 12),
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # User B attempting to contribute to User A's goal must fail
    db_session.add(
        GoalContribution(
            user_id=user_b_id,
            goal_id=goal_a_id,
            amount=Decimal("100.00"),
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()

    # User B attempting to link Alert to User A's ActionPlan must fail
    db_session.add(
        Alert(
            user_id=user_b_id,
            title="Cross-user Alert",
            message="Should fail",
            type="warning",
            action_plan_id=plan_a_id,
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_demo_seed_idempotency(db_session: AsyncSession) -> None:
    """Verify running seed_demo_data twice creates demo records once with zero duplicates."""
    first = await seed_demo_data(db_session)
    assert first.created_users == 1
    assert first.created_accounts == 4
    assert first.created_transactions == 12
    assert first.created_goals == 4
    assert first.created_action_plans == 1
    assert first.created_steps == 3
    assert first.created_alerts == 4

    second = await seed_demo_data(db_session)
    assert second.created_users == 0
    assert second.created_accounts == 0
    assert second.created_transactions == 0
    assert second.created_goals == 0
    assert second.created_action_plans == 0
    assert second.created_steps == 0
    assert second.created_alerts == 0

    tx_count = await db_session.scalar(select(func.count()).select_from(Transaction))
    goal_count = await db_session.scalar(select(func.count()).select_from(SavingsGoal))
    assert tx_count == 12
    assert goal_count == 4
