"""Pydantic v2 schemas for Alerts, ActionPlans, Copilot Chat, and AuditLogs."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import ConfigDict, Field

from app.schemas.common import (
    ActionPlanStatus,
    ActionStepStatus,
    ActionType,
    AlertType,
    CamelSchema,
    ChatSender,
    ImpactBadge,
    NonNegativeMoney,
    TransactionCategory,
    to_camel,
)


class ActionPlanStepRead(CamelSchema):
    """Human-in-the-loop action plan step (estimated savings only)."""

    id: uuid.UUID
    plan_id: uuid.UUID
    step_order: int
    title: str
    description: str
    estimated_saving: NonNegativeMoney
    category: TransactionCategory | Literal["General"]
    status: ActionStepStatus
    action_type: ActionType
    impact_badge: ImpactBadge
    executed_at: datetime | None = None


class ActionPlanGenerateRequest(CamelSchema):
    """Natural language prompt to synthesize an ActionPlan."""

    goal_prompt: str = Field(min_length=3, max_length=500)


class ActionPlanRead(CamelSchema):
    """ActionPlan response compatible with frontend ActionPlan interface."""

    id: uuid.UUID
    user_id: uuid.UUID
    goal_title: str
    target_savings: NonNegativeMoney
    timeframe: str
    summary: str
    status: ActionPlanStatus
    is_demo: bool
    created_at: datetime
    steps: list[ActionPlanStepRead] = Field(default_factory=list)


class ActionPlanStepExecutionResponse(CamelSchema):
    """Explicit HITL step execution response distinguishing estimated vs realized savings."""

    plan_id: uuid.UUID
    plan_status: ActionPlanStatus
    step: ActionPlanStepRead
    execution_mode: Literal["manual_action_required", "advisory_recorded"]
    manual_action_required: bool
    message: str
    estimated_saving: NonNegativeMoney
    realized_saving: NonNegativeMoney


class AlertRead(CamelSchema):
    """Alert notification compatible with frontend AlertNotification interface."""

    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    message: str
    type: AlertType
    is_read: bool
    action_label: str | None = None
    action_plan_id: uuid.UUID | None = None
    is_demo: bool
    created_at: datetime


class UnreadAlertCountResponse(CamelSchema):
    """Unread alert count."""

    unread_count: int


class MarkAllAlertsReadResponse(CamelSchema):
    """Count of alerts marked read."""

    marked_count: int


CopilotDataCardType = Literal[
    "breakdown",
    "anomaly",
    "projection",
    "income_vs_expenses",
    "savings_rate",
    "spending_categories",
    "goal_progress",
    "emergency_reserves",
    "savings_opportunities",
]


class DataCardDetail(CamelSchema):
    """Single key-value entry in a Copilot dataCard."""

    label: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=160)


class DataCard(CamelSchema):
    """Structured diagnostic card attached to a Copilot response."""

    type: CopilotDataCardType
    title: str = Field(min_length=1, max_length=160)
    details: list[DataCardDetail] = Field(default_factory=list, max_length=10)


class ChatSessionCreate(CamelSchema):
    """Create a Copilot chat session."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    title: str = Field(default="Financial Copilot", min_length=1, max_length=180)


class ChatSessionUpdate(CamelSchema):
    """Rename a Copilot chat session."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    title: str = Field(min_length=1, max_length=180)


class ChatSessionRead(CamelSchema):
    """Copilot chat session metadata."""

    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    last_message_preview: str | None = None


class ChatMessageCreate(CamelSchema):
    """User prompt submitted to Copilot Chat."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    content: str = Field(min_length=1, max_length=4000)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)


class ChatMessageRead(CamelSchema):
    """Chat message compatible with legacy ChatMessage interface."""

    id: uuid.UUID
    session_id: uuid.UUID
    user_id: uuid.UUID
    sender: ChatSender
    content: str
    suggested_prompts: list[str] | None = None
    data_card: DataCard | None = None
    action_plan_id: uuid.UUID | None = None
    created_at: datetime


class CopilotMessageRead(CamelSchema):
    """Rich Copilot message DTO supporting structured cards, insights, and recommendations."""

    id: uuid.UUID
    message_id: uuid.UUID
    session_id: uuid.UUID
    user_id: uuid.UUID
    sender: ChatSender
    role: Literal["user", "assistant"]
    content: str
    data_card: DataCard | None = None
    data_cards: list[DataCard] = Field(default_factory=list)
    insights: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    disclaimers: list[str] = Field(default_factory=list)
    suggested_prompts: list[str] | None = None
    suggested_questions: list[str] = Field(default_factory=list)
    action_plan_id: uuid.UUID | None = None
    created_at: datetime


class ChatSessionDetailRead(ChatSessionRead):
    """Chat session metadata along with persisted conversation history."""

    messages: list[CopilotMessageRead] = Field(default_factory=list)


class CopilotSendMessageResponse(CamelSchema):
    """Response returned after generating and persisting a Gemini Copilot reply."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    role: Literal["assistant"] = "assistant"
    content: str
    data_cards: list[DataCard] = Field(default_factory=list)
    insights: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    disclaimers: list[str] = Field(default_factory=list)
    suggested_questions: list[str] = Field(default_factory=list)
    created_at: datetime
    user_message: CopilotMessageRead
    assistant_message: CopilotMessageRead
    idempotent_replay: bool = False


class AuditLogRead(CamelSchema):
    """Audit trail entry."""

    id: uuid.UUID
    user_id: uuid.UUID
    event_type: str
    entity_type: str
    entity_id: uuid.UUID
    payload: dict[str, Any] | None = None
    created_at: datetime


AgentRunStatus = Literal[
    "running",
    "awaiting_approval",
    "completed",
    "rejected",
    "cancelled",
    "failed",
    "insufficient_data",
]


class AgentRunCreate(CamelSchema):
    """Create and run a new LangGraph Financial Action Agent workflow."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    objective: str = Field(min_length=3, max_length=600)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)


class AgentRunApproveRequest(CamelSchema):
    """Human approval decision resuming a paused LangGraph agent run."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    approved_step_ids: list[uuid.UUID] | None = None
    rejected_step_ids: list[uuid.UUID] | None = None
    plan_version: int | None = Field(default=None, ge=1)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)


class AgentRunRejectRequest(CamelSchema):
    """Explicit human rejection of an interrupted agent plan."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    reason: str | None = Field(default=None, max_length=500)
    plan_version: int | None = Field(default=None, ge=1)


class AgentRunReviseRequest(CamelSchema):
    """Human revision instructions causing LangGraph to regenerate and re-validate a plan."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    feedback: str = Field(min_length=3, max_length=1000)
    plan_version: int | None = Field(default=None, ge=1)


class AgentRunCancelRequest(CamelSchema):
    """Cancel an awaiting or running agent workflow safely."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    reason: str | None = Field(default=None, max_length=500)


class AgentRunRead(CamelSchema):
    """Persistent LangGraph agent workflow run state and linked HITL ActionPlan."""

    id: uuid.UUID
    user_id: uuid.UUID
    thread_id: str
    objective: str
    status: AgentRunStatus
    current_node: str
    plan_version: int
    revision_count: int
    action_plan_id: uuid.UUID | None = None
    action_plan: ActionPlanRead | None = None
    proposed_plan: dict[str, Any] | None = None
    risk_assessment: dict[str, Any] | None = None
    interruption_payload: dict[str, Any] | None = None
    execution_results: list[dict[str, Any]] | None = None
    state_snapshot: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
