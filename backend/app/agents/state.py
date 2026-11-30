"""Typed state schema for FinPilot AI LangGraph Financial Action Agent."""

from __future__ import annotations

from typing import Any, TypedDict


class AgentWorkflowState(TypedDict, total=False):
    """Persistent state stored inside LangGraph PostgreSQL checkpoints."""

    run_id: str
    thread_id: str
    user_id: str
    objective: str
    revision_feedback: str | None
    revision_count: int
    max_revisions: int
    plan_version: int
    current_node: str
    status: str

    insufficient_data: bool
    insufficient_reason: str | None

    financial_context: dict[str, Any]
    analysis: dict[str, Any]
    proposed_plan: dict[str, Any]

    validation_errors: list[str]
    validation_retries: int
    policy_violations: list[str]
    risk_assessment: dict[str, Any]

    persisted_plan_id: str | None
    step_ids: list[str]

    approval_payload: dict[str, Any] | None
    human_decision: dict[str, Any] | None

    execution_results: list[dict[str, Any]]
    audit_recorded: bool
    final_summary: str

    error_code: str | None
    error_message: str | None
    node_history: list[str]
