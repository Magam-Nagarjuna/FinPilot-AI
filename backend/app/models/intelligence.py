"""Alert, ActionPlan, ActionPlanStep, ChatSession, ChatMessage, and AuditLog models."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User

JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


class ActionPlan(TimestampMixin, Base):
    """AI-generated financial optimization plan (projected estimates only, not actual balances)."""

    __tablename__ = "action_plans"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="user_plan_id"),
        CheckConstraint("target_savings >= 0", name="target_savings_non_negative"),
        CheckConstraint(
            "status IN ('active', 'completed', 'in_progress')",
            name="status_valid",
        ),
        Index("ix_action_plans_user_created", "user_id", "created_at"),
        Index("ix_action_plans_user_status", "user_id", "status"),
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
    goal_title: Mapped[str] = mapped_column(String(240), nullable=False)
    target_savings: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(80), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped[User] = relationship(back_populates="action_plans")
    steps: Mapped[list[ActionPlanStep]] = relationship(
        back_populates="plan",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ActionPlanStep.step_order",
    )
    alerts: Mapped[list[Alert]] = relationship(
        back_populates="action_plan",
        overlaps="alerts,user",
    )
    chat_messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="action_plan",
        overlaps="chat_messages,messages,session,user",
    )


class ActionPlanStep(TimestampMixin, Base):
    """Individual human-in-the-loop step inside an ActionPlan."""

    __tablename__ = "action_plan_steps"
    __table_args__ = (
        UniqueConstraint("plan_id", "step_order", name="plan_step_order"),
        CheckConstraint("estimated_saving >= 0", name="estimated_saving_non_negative"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'executed', 'dismissed')",
            name="status_valid",
        ),
        CheckConstraint(
            "action_type IN ('freeze_subscription', 'set_budget_cap', 'auto_transfer', 'negotiate_bill', 'swap_expense')",
            name="action_type_valid",
        ),
        CheckConstraint(
            "impact_badge IN ('High', 'Medium', 'Quick Win')",
            name="impact_badge_valid",
        ),
        CheckConstraint(
            "(status != 'executed') OR (executed_at IS NOT NULL)",
            name="executed_requires_timestamp",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("action_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_saving: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    impact_badge: Mapped[str] = mapped_column(String(20), nullable=False)
    executed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    execution_key: Mapped[str | None] = mapped_column(
        String(128),
        unique=True,
        nullable=True,
    )
    version_id: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    __mapper_args__ = {"version_id_col": version_id}

    plan: Mapped[ActionPlan] = relationship(back_populates="steps")


class Alert(TimestampMixin, Base):
    """Sentinel notification scoped to a single user and optional same-owner action plan."""

    __tablename__ = "alerts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "action_plan_id"],
            ["action_plans.user_id", "action_plans.id"],
            name="alert_same_owner_plan",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "type IN ('warning', 'alert', 'tip', 'info')",
            name="type_valid",
        ),
        Index("ix_alerts_user_read", "user_id", "is_read"),
        Index("ix_alerts_user_read_created", "user_id", "is_read", "created_at"),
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
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    action_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    action_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped[User] = relationship(
        back_populates="alerts",
        overlaps="action_plan,alerts",
    )
    action_plan: Mapped[ActionPlan | None] = relationship(
        back_populates="alerts",
        overlaps="alerts,user",
    )


class ChatSession(TimestampMixin, Base):
    """Persistent conversational session for FinPilot AI Copilot."""

    __tablename__ = "chat_sessions"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="user_chat_session_id"),
        Index("ix_chat_sessions_user_updated", "user_id", "updated_at"),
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
    title: Mapped[str] = mapped_column(String(180), default="Financial Copilot", nullable=False)

    user: Mapped[User] = relationship(back_populates="chat_sessions")
    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ChatMessage.created_at",
        overlaps="action_plan,chat_messages",
    )


class ChatMessage(TimestampMixin, Base):
    """Message inside a user's ChatSession with optional structured card or triggered ActionPlan."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "session_id"],
            ["chat_sessions.user_id", "chat_sessions.id"],
            name="msg_same_owner_session",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "action_plan_id"],
            ["action_plans.user_id", "action_plans.id"],
            name="msg_same_owner_plan",
            ondelete="SET NULL",
        ),
        CheckConstraint("sender IN ('user', 'copilot')", name="sender_valid"),
        Index("ix_chat_messages_session_created", "session_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_prompts: Mapped[list[str] | None] = mapped_column(JSON_VARIANT, nullable=True)
    data_card: Mapped[dict[str, Any] | None] = mapped_column(JSON_VARIANT, nullable=True)
    action_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )

    session: Mapped[ChatSession] = relationship(
        back_populates="messages",
        overlaps="action_plan,chat_messages,messages",
    )
    action_plan: Mapped[ActionPlan | None] = relationship(
        back_populates="chat_messages",
        overlaps="chat_messages,messages,session",
    )


class AuditLog(TimestampMixin, Base):
    """Immutable audit trail for HITL step executions, deposits, and auth events."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_user_created", "user_id", "created_at"),
        Index(
            "ix_audit_logs_unique_step_execution",
            "entity_id",
            unique=True,
            postgresql_where=text(
                "event_type = 'action_step_executed' AND entity_type = 'action_plan_step'"
            ),
        ),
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
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON_VARIANT, nullable=True)

    user: Mapped[User] = relationship(back_populates="audit_logs")


class AgentRun(TimestampMixin, Base):
    """Durable metadata & ownership record linking LangGraph threads to ActionPlans and approvals."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_agent_run_owner"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_agent_run_user_idempotency"),
        CheckConstraint(
            "status IN ('running', 'awaiting_approval', 'completed', 'rejected', 'cancelled', 'failed', 'insufficient_data')",
            name="ck_agent_run_status",
        ),
        CheckConstraint("plan_version >= 1", name="ck_agent_run_plan_version"),
        CheckConstraint("revision_count >= 0", name="ck_agent_run_revision_count"),
        Index("ix_agent_runs_user_created", "user_id", "created_at"),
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
    thread_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="running", nullable=False)
    current_node: Mapped[str] = mapped_column(String(80), default="start", nullable=False)
    plan_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    revision_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    action_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("action_plans.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    proposed_plan: Mapped[dict[str, Any] | None] = mapped_column(JSON_VARIANT, nullable=True)
    risk_assessment: Mapped[dict[str, Any] | None] = mapped_column(JSON_VARIANT, nullable=True)
    interruption_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON_VARIANT, nullable=True)
    execution_results: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON_VARIANT, nullable=True)
    state_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON_VARIANT, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
