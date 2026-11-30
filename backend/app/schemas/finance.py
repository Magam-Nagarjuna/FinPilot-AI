"""Pydantic v2 schemas for FinancialAccount, Transaction, SavingsGoal, GoalContribution, and Dashboard."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import ConfigDict, Field

from app.schemas.common import (
    AccountCategory,
    CamelSchema,
    NonNegativeMoney,
    PositiveMoney,
    TransactionCategory,
    TransactionStatus,
    TransactionType,
    to_camel,
)
from app.schemas.intelligence import ActionPlanRead


class FinancialAccountCreate(CamelSchema):
    """Create a financial account."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=1, max_length=80)
    account_type: AccountCategory
    currency: str = Field(default="INR", min_length=3, max_length=3)
    current_balance: NonNegativeMoney = Field(default=Decimal("0.00"))


class FinancialAccountUpdate(CamelSchema):
    """Update allowed account metadata (balance modifications are forbidden)."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str | None = Field(default=None, min_length=1, max_length=80)
    account_type: AccountCategory | None = None


class FinancialAccountRead(CamelSchema):
    """Read-only financial account response."""

    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    account_type: AccountCategory
    currency: str
    current_balance: NonNegativeMoney
    is_demo: bool
    created_at: datetime


class TransactionCreate(CamelSchema):
    """Create a transaction matching frontend AddTransactionModal payload."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    account_id: uuid.UUID
    title: str = Field(min_length=1, max_length=200)
    category: TransactionCategory
    amount: PositiveMoney
    type: TransactionType
    occurred_on: date
    status: TransactionStatus = "completed"


class TransactionUpdate(CamelSchema):
    """Update mutable transaction fields with full balance reconciliation."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    account_id: uuid.UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    category: TransactionCategory | None = None
    amount: PositiveMoney | None = None
    type: TransactionType | None = None
    occurred_on: date | None = None
    status: TransactionStatus | None = None


class TransactionRead(CamelSchema):
    """Transaction response compatible with frontend Transaction interface."""

    id: uuid.UUID
    user_id: uuid.UUID
    account_id: uuid.UUID
    account_name: str | None = None
    title: str
    category: TransactionCategory
    amount: PositiveMoney
    type: TransactionType
    occurred_on: date
    status: TransactionStatus
    is_anomaly: bool
    anomaly_score: float | None = None
    anomaly_reason: str | None = None
    is_demo: bool
    created_at: datetime


class TransactionListResponse(CamelSchema):
    """Paginated transaction query response."""

    items: list[TransactionRead]
    total: int
    limit: int
    offset: int


class SavingsGoalCreate(CamelSchema):
    """Create a savings goal matching frontend GoalsView form."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=1, max_length=160)
    target_amount: PositiveMoney
    deadline: date
    category: str = Field(default="Target Asset", min_length=1, max_length=60)
    icon: str = Field(default="Target", min_length=1, max_length=40)
    color: str = Field(default="#8b5cf6", min_length=4, max_length=20)
    monthly_contribution_target: NonNegativeMoney = Field(default=Decimal("0.00"))


class SavingsGoalUpdate(CamelSchema):
    """Partial savings goal update."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str | None = Field(default=None, min_length=1, max_length=160)
    target_amount: PositiveMoney | None = None
    deadline: date | None = None
    category: str | None = Field(default=None, min_length=1, max_length=60)
    icon: str | None = Field(default=None, min_length=1, max_length=40)
    color: str | None = Field(default=None, min_length=4, max_length=20)
    monthly_contribution_target: NonNegativeMoney | None = None


class SavingsGoalRead(CamelSchema):
    """SavingsGoal response compatible with frontend SavingsGoal interface."""

    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    target_amount: PositiveMoney
    current_amount: NonNegativeMoney
    deadline: date
    category: str
    icon: str
    color: str
    monthly_contribution_target: NonNegativeMoney
    progress_percent: int = 0
    is_demo: bool
    created_at: datetime


class GoalContributionCreate(CamelSchema):
    """Atomic deposit request into a user's savings goal."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    amount: PositiveMoney
    account_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=255)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)


class GoalContributionRead(CamelSchema):
    """Contribution receipt."""

    id: uuid.UUID
    user_id: uuid.UUID
    goal_id: uuid.UUID
    account_id: uuid.UUID | None
    transaction_id: uuid.UUID | None
    amount: PositiveMoney
    contributed_at: datetime
    note: str | None


class GoalContributionResult(CamelSchema):
    """Full atomic receipt returned after contributing to a goal."""

    contribution: GoalContributionRead
    goal: SavingsGoalRead
    account_balance: NonNegativeMoney
    transaction: TransactionRead


class CategoryBreakdownItem(CamelSchema):
    """Aggregated ordinary expense per category."""

    category: str
    amount: NonNegativeMoney
    percentage: float
    transaction_count: int


class CashflowPoint(CamelSchema):
    """Single month cashflow point excluding internal savings transfers."""

    month: str
    month_label: str
    income: NonNegativeMoney
    expense: NonNegativeMoney
    savings: Decimal = Field(max_digits=14, decimal_places=2)


class DashboardSummaryResponse(CamelSchema):
    """Dynamic PostgreSQL-backed dashboard summary."""

    total_balance: NonNegativeMoney
    monthly_income: NonNegativeMoney
    monthly_expenses: NonNegativeMoney
    monthly_savings: Decimal = Field(max_digits=14, decimal_places=2)
    savings_rate: int = Field(ge=0, le=100)
    emergency_reserve_days: int = Field(ge=0)
    period_month: str
    spending_categories: list[CategoryBreakdownItem]
    cashflow_history: list[CashflowPoint]
    recent_transactions: list[TransactionRead]
    savings_goals: list[SavingsGoalRead]
    active_action_plans: list[ActionPlanRead] = Field(default_factory=list)
    anomaly_count: int = 0
    account_count: int = 0
