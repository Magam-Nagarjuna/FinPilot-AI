"""FinancialAccount, Transaction, SavingsGoal, and GoalContribution models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, utc_now

if TYPE_CHECKING:
    from app.models.user import User

TRANSACTION_CATEGORIES = (
    "Food & Dining",
    "Shopping",
    "Education & Books",
    "Housing & Rent",
    "Entertainment",
    "Transport",
    "Utilities",
    "Freelance / Income",
    "Investments",
    "Health & Fitness",
)

_CATEGORIES_SQL = ", ".join(f"'{cat}'" for cat in TRANSACTION_CATEGORIES)


class FinancialAccount(TimestampMixin, Base):
    """User-owned bank, UPI, savings, or cash account holding actual balance."""

    __tablename__ = "financial_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="user_account_name"),
        UniqueConstraint("user_id", "id", name="user_account_id"),
        CheckConstraint(
            "account_type IN ('bank', 'upi', 'savings', 'cash')",
            name="account_type_valid",
        ),
        CheckConstraint("current_balance >= 0", name="balance_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)
    current_balance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    version_id: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    __mapper_args__ = {"version_id_col": version_id}

    user: Mapped[User] = relationship(back_populates="accounts")
    transactions: Mapped[list[Transaction]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="user,transactions",
    )
    goal_contributions: Mapped[list[GoalContribution]] = relationship(
        back_populates="account",
        overlaps="contributions,goal,goal_contribution,transaction,user",
    )


class Transaction(TimestampMixin, Base):
    """User financial ledger transaction scoped to a same-owner account."""

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="user_transaction_id"),
        ForeignKeyConstraint(
            ["user_id", "account_id"],
            ["financial_accounts.user_id", "financial_accounts.id"],
            name="tx_same_owner_account",
            ondelete="CASCADE",
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("type IN ('income', 'expense')", name="type_valid"),
        CheckConstraint(
            f"category IN ({_CATEGORIES_SQL})",
            name="category_valid",
        ),
        CheckConstraint(
            "status IN ('completed', 'pending', 'flagged')",
            name="status_valid",
        ),
        Index("ix_transactions_user_occurred", "user_id", "occurred_on"),
        Index("ix_transactions_user_anomaly", "user_id", "is_anomaly"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="completed", nullable=False)
    is_anomaly: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    anomaly_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped[User] = relationship(
        back_populates="transactions",
        overlaps="account,transactions",
    )
    account: Mapped[FinancialAccount] = relationship(
        back_populates="transactions",
        overlaps="user,transactions",
    )
    goal_contribution: Mapped[GoalContribution | None] = relationship(
        back_populates="transaction",
        uselist=False,
        overlaps="account,contributions,goal,goal_contributions,user",
    )


class SavingsGoal(TimestampMixin, Base):
    """Dedicated savings target vault owned by a user."""

    __tablename__ = "savings_goals"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="user_goal_id"),
        CheckConstraint("target_amount > 0", name="target_amount_positive"),
        CheckConstraint("current_amount >= 0", name="current_amount_non_negative"),
        CheckConstraint(
            "monthly_contribution_target >= 0",
            name="monthly_target_non_negative",
        ),
        Index("ix_savings_goals_user_deadline", "user_id", "deadline"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    target_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    current_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    deadline: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    icon: Mapped[str] = mapped_column(String(40), default="Target", nullable=False)
    color: Mapped[str] = mapped_column(String(20), default="#8b5cf6", nullable=False)
    monthly_contribution_target: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        default=Decimal("0.00"),
        nullable=False,
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    version_id: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    __mapper_args__ = {"version_id_col": version_id}

    user: Mapped[User] = relationship(back_populates="savings_goals")
    contributions: Mapped[list[GoalContribution]] = relationship(
        back_populates="goal",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="account,goal_contribution,goal_contributions,transaction,user",
    )


class GoalContribution(TimestampMixin, Base):
    """Atomic deposit record linking a user's savings goal and optional source account."""

    __tablename__ = "goal_contributions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "goal_id"],
            ["savings_goals.user_id", "savings_goals.id"],
            name="contrib_same_owner_goal",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "account_id"],
            ["financial_accounts.user_id", "financial_accounts.id"],
            name="contrib_same_owner_account",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["user_id", "transaction_id"],
            ["transactions.user_id", "transactions.id"],
            name="contrib_same_owner_tx",
            ondelete="SET NULL",
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_goal_contributions_goal_date", "goal_id", "contributed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        index=True,
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        unique=True,
        nullable=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    contributed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)

    user: Mapped[User] = relationship(
        back_populates="goal_contributions",
        overlaps="account,contributions,goal,goal_contribution,transaction",
    )
    goal: Mapped[SavingsGoal] = relationship(
        back_populates="contributions",
        overlaps="account,goal_contribution,goal_contributions,transaction,user",
    )
    account: Mapped[FinancialAccount | None] = relationship(
        back_populates="goal_contributions",
        overlaps="contributions,goal,goal_contribution,transaction,user",
    )
    transaction: Mapped[Transaction | None] = relationship(
        back_populates="goal_contribution",
        overlaps="account,contributions,goal,goal_contributions,user",
    )
