"""Agent orchestration service managing LangGraph checkpoints, HITL approvals, and isolation."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, status
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.agents.graph import get_agent_graph
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.exceptions import AppException
from app.models.intelligence import ActionPlan, AgentRun, AuditLog
from app.schemas.intelligence import (
    ActionPlanRead,
    AgentRunApproveRequest,
    AgentRunCancelRequest,
    AgentRunCreate,
    AgentRunRead,
    AgentRunRejectRequest,
    AgentRunReviseRequest,
)
from app.services import audit_service
from app.services.gemini_service import GeminiService, get_gemini_service


@dataclass(frozen=True)
class AgentRuntimeContext:
    """Runtime dependencies injected into LangGraph nodes without long-lived DB locks."""

    session_factory: async_sessionmaker[AsyncSession]
    checkpoint_dsn: str
    gemini: GeminiService


def get_agent_session_factory() -> async_sessionmaker[AsyncSession]:
    """Dependency providing the async session factory for short node transactions."""
    return AsyncSessionLocal


def get_agent_checkpoint_dsn() -> str:
    """Dependency providing the PostgreSQL DSN for LangGraph checkpointing."""
    return settings.DATABASE_URL


def get_agent_runtime_context(
    session_factory: async_sessionmaker[AsyncSession] = Depends(get_agent_session_factory),
    checkpoint_dsn: str = Depends(get_agent_checkpoint_dsn),
    gemini: GeminiService = Depends(get_gemini_service),
) -> AgentRuntimeContext:
    """Compose dependencies needed for LangGraph agent execution."""
    return AgentRuntimeContext(
        session_factory=session_factory,
        checkpoint_dsn=checkpoint_dsn,
        gemini=gemini,
    )


def _extract_interrupt_payload(graph_result: dict[str, Any]) -> dict[str, Any] | None:
    raw_interrupts = graph_result.get("__interrupt__")
    if not raw_interrupts:
        return None
    first = raw_interrupts[0]
    val = getattr(first, "value", first)
    return val if isinstance(val, dict) else {"prompt": str(val)}


def _compact_snapshot(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "currentNode": state.get("current_node"),
        "nodeHistory": state.get("node_history") or [],
        "analysis": state.get("analysis"),
        "policyViolations": state.get("policy_violations") or [],
        "validationErrors": state.get("validation_errors") or [],
        "insufficientData": bool(state.get("insufficient_data", False)),
        "insufficientReason": state.get("insufficient_reason"),
        "finalSummary": state.get("final_summary"),
    }


def _build_agent_run_dto(
    run_row: AgentRun,
    plan_obj: ActionPlan | None,
) -> AgentRunRead:
    action_plan_dto = ActionPlanRead.model_validate(plan_obj) if plan_obj is not None else None
    return AgentRunRead(
        id=run_row.id,
        user_id=run_row.user_id,
        thread_id=run_row.thread_id,
        objective=run_row.objective,
        status=run_row.status,  # type: ignore[arg-type]
        current_node=run_row.current_node,
        plan_version=run_row.plan_version,
        revision_count=run_row.revision_count,
        action_plan_id=run_row.action_plan_id,
        action_plan=action_plan_dto,
        proposed_plan=run_row.proposed_plan,
        risk_assessment=run_row.risk_assessment,
        interruption_payload=run_row.interruption_payload,
        execution_results=run_row.execution_results,
        state_snapshot=run_row.state_snapshot,
        error_code=run_row.error_code,
        error_message=run_row.error_message,
        created_at=run_row.created_at,
        updated_at=run_row.updated_at,
    )


async def _serialize_agent_run(db: AsyncSession, run_row: AgentRun) -> AgentRunRead:
    plan_obj: ActionPlan | None = None
    if run_row.action_plan_id is not None:
        plan_obj = await db.scalar(
            select(ActionPlan)
            .options(selectinload(ActionPlan.steps))
            .where(
                ActionPlan.id == run_row.action_plan_id,
                ActionPlan.user_id == run_row.user_id,
            )
        )
    return _build_agent_run_dto(run_row, plan_obj)


async def _get_owned_run(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    for_update: bool = False,
) -> AgentRun:
    stmt = select(AgentRun).where(AgentRun.id == run_id)
    if for_update:
        stmt = stmt.with_for_update()
    run_row = await db.scalar(stmt)
    if run_row is None:
        raise AppException(
            message="Agent workflow run not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="agent_run_not_found",
        )
    if run_row.user_id != user_id:
        raise AppException(
            message="You do not have access to this agent workflow run.",
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="forbidden",
        )
    return run_row


async def _find_resume_idempotent_replay(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    idempotency_key: str,
) -> bool:
    logs = (
        await db.scalars(
            select(AuditLog)
            .where(
                AuditLog.user_id == user_id,
                AuditLog.event_type == "agent_run_decision_recorded",
                AuditLog.entity_type == "agent_run",
                AuditLog.entity_id == run_id,
            )
            .order_by(AuditLog.created_at.desc())
            .limit(20)
        )
    ).all()
    for entry in logs:
        if entry.payload and entry.payload.get("idempotency_key") == idempotency_key:
            return True
    return False


async def start_agent_run(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    payload: AgentRunCreate,
    runtime: AgentRuntimeContext,
    header_idempotency_key: str | None = None,
) -> AgentRunRead:
    """Create an owned AgentRun and advance LangGraph until HITL interrupt or completion."""
    effective_idem = (payload.idempotency_key or header_idempotency_key or "").strip() or None
    if effective_idem and len(effective_idem) > 128:
        effective_idem = effective_idem[:128]

    if effective_idem:
        existing = await db.scalar(
            select(AgentRun).where(
                AgentRun.user_id == user_id,
                AgentRun.idempotency_key == effective_idem,
            )
        )
        if existing is not None:
            return await _serialize_agent_run(db, existing)

    run_id = uuid.uuid4()
    thread_id = f"user-{user_id}-run-{run_id}"
    run_row = AgentRun(
        id=run_id,
        user_id=user_id,
        thread_id=thread_id,
        objective=payload.objective.strip(),
        status="running",
        current_node="start",
        plan_version=1,
        revision_count=0,
        idempotency_key=effective_idem,
    )
    db.add(run_row)
    audit_service.record_audit_event(
        db,
        user_id=user_id,
        event_type="agent_run_started",
        entity_type="agent_run",
        entity_id=run_id,
        payload={"thread_id": thread_id, "objective": run_row.objective[:200]},
    )
    # Commit initial row BEFORE calling LangGraph so zero DB locks/transactions stay open during AI I/O.
    await db.commit()

    graph = get_agent_graph(runtime.checkpoint_dsn)
    initial_state = {
        "run_id": str(run_id),
        "thread_id": thread_id,
        "user_id": str(user_id),
        "objective": run_row.objective,
        "revision_feedback": None,
        "revision_count": 0,
        "max_revisions": int(settings.AGENT_MAX_REVISIONS),
        "plan_version": 1,
        "validation_retries": 0,
        "status": "running",
        "node_history": [],
    }
    graph_config = {
        "configurable": {
            "thread_id": thread_id,
            "session_factory": runtime.session_factory,
            "gemini": runtime.gemini,
        },
        "recursion_limit": int(settings.AGENT_GRAPH_RECURSION_LIMIT),
    }

    try:
        result = await graph.ainvoke(initial_state, config=graph_config)
        return await _persist_graph_outcome(db, user_id=user_id, run_id=run_id, result=result)
    except Exception as exc:
        return await _persist_unexpected_error(db, user_id=user_id, run_id=run_id, exc=exc)


async def list_agent_runs(db: AsyncSession, user_id: uuid.UUID) -> list[AgentRunRead]:
    """List LangGraph agent runs owned by the authenticated user without N+1 queries."""
    rows = (
        await db.scalars(
            select(AgentRun)
            .where(AgentRun.user_id == user_id)
            .order_by(AgentRun.created_at.desc())
        )
    ).all()
    if not rows:
        return []

    plan_ids = list({row.action_plan_id for row in rows if row.action_plan_id is not None})
    plans_by_id: dict[uuid.UUID, ActionPlan] = {}
    if plan_ids:
        plans = (
            await db.scalars(
                select(ActionPlan)
                .options(selectinload(ActionPlan.steps))
                .where(
                    ActionPlan.id.in_(plan_ids),
                    ActionPlan.user_id == user_id,
                )
            )
        ).all()
        plans_by_id = {plan.id: plan for plan in plans}

    return [
        _build_agent_run_dto(
            row,
            plans_by_id.get(row.action_plan_id) if row.action_plan_id is not None else None,
        )
        for row in rows
    ]


async def get_agent_run(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
) -> AgentRunRead:
    """Fetch a single owned AgentRun with linked ActionPlan steps."""
    row = await _get_owned_run(db, user_id=user_id, run_id=run_id)
    return await _serialize_agent_run(db, row)


async def _resume_interrupted_run(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    expected_plan_version: int | None,
    resume_payload_builder: Callable[[AgentRun], dict[str, Any]],
    runtime: AgentRuntimeContext,
    idempotency_key: str | None = None,
    allow_revision_limit_check: bool = False,
) -> AgentRunRead:
    """Atomically claim an interrupted AgentRun, release DB lock, then resume LangGraph checkpoint."""
    clean_idem = (idempotency_key or "").strip() or None
    if clean_idem and len(clean_idem) > 128:
        clean_idem = clean_idem[:128]

    run_row = await _get_owned_run(db, user_id=user_id, run_id=run_id, for_update=True)

    if clean_idem and await _find_resume_idempotent_replay(
        db, user_id=user_id, run_id=run_id, idempotency_key=clean_idem
    ):
        dto = await _serialize_agent_run(db, run_row)
        await db.rollback()
        return dto

    if run_row.status != "awaiting_approval":
        current_status = run_row.status
        await db.rollback()
        raise AppException(
            message=f"Agent run is currently '{current_status}' and is not awaiting approval.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="agent_run_not_awaiting_approval",
        )

    if expected_plan_version is not None and expected_plan_version != run_row.plan_version:
        await db.rollback()
        raise AppException(
            message="Provided planVersion does not match the active plan awaiting approval.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="stale_plan_version",
        )

    if allow_revision_limit_check and run_row.revision_count >= int(settings.AGENT_MAX_REVISIONS):
        await db.rollback()
        raise AppException(
            message="Maximum plan revision limit reached for this workflow run.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="revision_limit_reached",
        )

    resume_payload = resume_payload_builder(run_row)
    # Claim run atomically BEFORE releasing DB lock so concurrent requests cannot double-resume.
    run_row.status = "running"
    audit_service.record_audit_event(
        db,
        user_id=user_id,
        event_type="agent_run_decision_recorded",
        entity_type="agent_run",
        entity_id=run_id,
        payload={
            "decision": resume_payload.get("decision"),
            "plan_version": run_row.plan_version,
            "idempotency_key": clean_idem,
        },
    )
    await db.commit()

    graph = get_agent_graph(runtime.checkpoint_dsn)
    graph_config = {
        "configurable": {
            "thread_id": run_row.thread_id,
            "session_factory": runtime.session_factory,
            "gemini": runtime.gemini,
        },
        "recursion_limit": int(settings.AGENT_GRAPH_RECURSION_LIMIT),
    }

    try:
        result = await graph.ainvoke(Command(resume=resume_payload), config=graph_config)
        return await _persist_graph_outcome(db, user_id=user_id, run_id=run_id, result=result)
    except Exception as exc:
        return await _persist_unexpected_error(db, user_id=user_id, run_id=run_id, exc=exc)


async def approve_agent_run(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    payload: AgentRunApproveRequest,
    runtime: AgentRuntimeContext,
    header_idempotency_key: str | None = None,
) -> AgentRunRead:
    """Resume an interrupted run to execute approved action steps."""

    def _build_resume(run_row: AgentRun) -> dict[str, Any]:
        plan_steps = (run_row.proposed_plan or {}).get("steps") or []
        valid_ids = {str(s["id"]) for s in plan_steps if "id" in s}

        if payload.approved_step_ids is not None:
            approved_ids = [str(sid) for sid in payload.approved_step_ids]
        else:
            approved_ids = [str(s["id"]) for s in plan_steps if "id" in s]

        rejected_ids = [str(sid) for sid in (payload.rejected_step_ids or [])]

        if not approved_ids:
            raise AppException(
                message="At least one step ID must be approved.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                error_code="empty_approval",
            )
        unknown = [sid for sid in approved_ids if sid not in valid_ids]
        if unknown:
            raise AppException(
                message="Approved step ID does not belong to the active plan version.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                error_code="invalid_step_id",
            )

        return {
            "decision": "approve",
            "approved_step_ids": approved_ids,
            "rejected_step_ids": rejected_ids,
            "plan_version": run_row.plan_version,
            "actor_user_id": str(user_id),
        }

    return await _resume_interrupted_run(
        db,
        user_id=user_id,
        run_id=run_id,
        expected_plan_version=payload.plan_version,
        resume_payload_builder=_build_resume,
        runtime=runtime,
        idempotency_key=payload.idempotency_key or header_idempotency_key,
    )


async def reject_agent_run(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    payload: AgentRunRejectRequest,
    runtime: AgentRuntimeContext,
) -> AgentRunRead:
    """Reject proposed plan and terminate the LangGraph workflow cleanly."""
    return await _resume_interrupted_run(
        db,
        user_id=user_id,
        run_id=run_id,
        expected_plan_version=payload.plan_version,
        resume_payload_builder=lambda row: {
            "decision": "reject",
            "reason": payload.reason or "Rejected by user.",
            "plan_version": row.plan_version,
            "actor_user_id": str(user_id),
        },
        runtime=runtime,
    )


async def revise_agent_run(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    payload: AgentRunReviseRequest,
    runtime: AgentRuntimeContext,
) -> AgentRunRead:
    """Send user revision feedback back into LangGraph to regenerate & re-interrupt with a new plan version."""
    return await _resume_interrupted_run(
        db,
        user_id=user_id,
        run_id=run_id,
        expected_plan_version=payload.plan_version,
        resume_payload_builder=lambda row: {
            "decision": "revise",
            "feedback": payload.feedback.strip(),
            "plan_version": row.plan_version,
            "actor_user_id": str(user_id),
        },
        runtime=runtime,
        allow_revision_limit_check=True,
    )


async def cancel_agent_run(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    payload: AgentRunCancelRequest,
    runtime: AgentRuntimeContext,
) -> AgentRunRead:
    """Cancel an awaiting agent workflow cleanly via LangGraph interrupt resumption."""
    return await _resume_interrupted_run(
        db,
        user_id=user_id,
        run_id=run_id,
        expected_plan_version=None,
        resume_payload_builder=lambda row: {
            "decision": "cancel",
            "reason": payload.reason or "Cancelled by user.",
            "plan_version": row.plan_version,
            "actor_user_id": str(user_id),
        },
        runtime=runtime,
    )


async def _persist_graph_outcome(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    result: dict[str, Any],
) -> AgentRunRead:
    run_row = await _get_owned_run(db, user_id=user_id, run_id=run_id, for_update=True)
    interrupt_payload = _extract_interrupt_payload(result)

    if interrupt_payload is not None:
        run_row.status = "awaiting_approval"
        run_row.current_node = "human_approval_interrupt"
        run_row.interruption_payload = interrupt_payload
    else:
        run_row.status = str(result.get("status") or "completed")
        run_row.current_node = str(result.get("current_node") or "final_summary")
        run_row.interruption_payload = None

    run_row.plan_version = int(result.get("plan_version") or run_row.plan_version)
    run_row.revision_count = int(result.get("revision_count") or run_row.revision_count)
    if result.get("persisted_plan_id"):
        run_row.action_plan_id = uuid.UUID(str(result["persisted_plan_id"]))
    run_row.proposed_plan = result.get("proposed_plan")
    run_row.risk_assessment = result.get("risk_assessment")
    run_row.execution_results = result.get("execution_results")
    run_row.state_snapshot = _compact_snapshot(result)
    run_row.error_code = result.get("error_code")
    run_row.error_message = result.get("error_message")

    await db.commit()
    await db.refresh(run_row)
    return await _serialize_agent_run(db, run_row)


async def _persist_unexpected_error(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    exc: Exception,
) -> AgentRunRead:
    run_row = await _get_owned_run(db, user_id=user_id, run_id=run_id, for_update=True)
    run_row.status = "failed"
    run_row.error_code = getattr(exc, "error_code", "agent_workflow_error")
    run_row.error_message = str(exc)[:1000]
    logger.error(
        "agent_workflow_failed run_id=%s error_code=%s exc_type=%s",
        run_id,
        run_row.error_code,
        type(exc).__name__,
    )
    await db.commit()
    await db.refresh(run_row)
    return await _serialize_agent_run(db, run_row)
