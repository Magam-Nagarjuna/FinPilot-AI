"""Tests for Pydantic v2 schema validation and sensitive field exclusion."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas import (
    ActionPlanRead,
    GoalContributionCreate,
    RefreshTokenRead,
    SavingsGoalCreate,
    TransactionCreate,
    UserCreate,
    UserRead,
)


def test_user_read_never_exposes_hashed_password() -> None:
    class _OrmUser:
        id = uuid.uuid4()
        email = "user@finpilot.ai"
        hashed_password = "super-secret-argon2-hash"
        full_name = "Test User"
        plan_label = "Pro"
        role = "user"
        credit_score = 780
        is_active = True
        is_demo = False
        created_at = datetime.now(UTC)

    dto = UserRead.model_validate(_OrmUser())
    dumped = dto.model_dump(by_alias=True)
    assert "hashed_password" not in dumped
    assert "hashedPassword" not in dumped
    assert dumped["fullName"] == "Test User"


def test_refresh_token_read_never_exposes_token_hash() -> None:
    class _OrmToken:
        id = uuid.uuid4()
        user_id = uuid.uuid4()
        token_hash = "sha256-secret-digest"
        expires_at = datetime.now(UTC)
        revoked_at = None
        created_at = datetime.now(UTC)

    dto = RefreshTokenRead.model_validate(_OrmToken())
    dumped = dto.model_dump(by_alias=True)
    assert "token_hash" not in dumped
    assert "tokenHash" not in dumped


def test_transaction_create_validates_amount_category_and_status() -> None:
    valid = TransactionCreate(
        account_id=uuid.uuid4(),
        title="Electricity Bill",
        category="Utilities",
        amount=Decimal("1420.50"),
        type="expense",
        occurred_on=date(2026, 10, 16),
    )
    assert valid.amount == Decimal("1420.50")

    with pytest.raises(ValidationError):
        TransactionCreate(
            account_id=uuid.uuid4(),
            title="Zero Tx",
            category="Utilities",
            amount=Decimal("0.00"),
            type="expense",
            occurred_on=date(2026, 10, 16),
        )

    with pytest.raises(ValidationError):
        TransactionCreate(
            account_id=uuid.uuid4(),
            title="Bad Category",
            category="Crypto Gambling",  # type: ignore[arg-type]
            amount=Decimal("500.00"),
            type="expense",
            occurred_on=date(2026, 10, 16),
        )


def test_goal_and_user_validation() -> None:
    goal = SavingsGoalCreate(
        name="Emergency Buffer",
        target_amount=Decimal("60000.00"),
        deadline=date(2026, 12, 31),
        monthly_contribution_target=Decimal("5000.00"),
    )
    assert goal.target_amount == Decimal("60000.00")

    with pytest.raises(ValidationError):
        GoalContributionCreate(amount=Decimal("-10.00"))

    user = UserCreate(
        email="  DemoUser@Example.COM ",
        password="strongpassword123",
        full_name="Demo User",
    )
    assert user.email == "demouser@example.com"

    with pytest.raises(ValidationError):
        UserCreate(
            email="not-an-email",
            password="strongpassword123",
            full_name="Bad Email",
        )


def test_action_plan_schema_camel_case() -> None:
    plan = ActionPlanRead(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        goal_title="Save ₹5,000",
        target_savings=Decimal("5000.00"),
        timeframe="30 Days",
        summary="Projected optimization plan",
        status="active",
        is_demo=True,
        created_at=datetime.now(UTC),
        steps=[],
    )
    dumped = plan.model_dump(by_alias=True)
    assert dumped["goalTitle"] == "Save ₹5,000"
    assert dumped["targetSavings"] == Decimal("5000.00")
