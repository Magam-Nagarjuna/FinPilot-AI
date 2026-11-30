"""Action Plans HITL approval, dismissal, and execution safety service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.policies import validate_step_execution_policy
from app.core.exceptions import AppException
from app.models.intelligence import ActionPlan, ActionPlanStep
from app.schemas.intelligence import (
    ActionPlanRead,
    ActionPlanStepExecutionResponse,
    ActionPlanStepRead,
)
from app.services.audit_service import record_audit_event


def _compute_plan_status(steps: list[ActionPlanStep]) -> str:
    if steps and all(s.status in {"executed", "dismissed"} for s in steps):
        return "completed"
    if any(s.status in {"executed", "dismissed", "approved"} for s in steps):
        return "in_progress"
    return "active"


async def list_action_plans(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> list[ActionPlanRead]:
    """List all action plans with their steps for the authenticated user."""
    rows = (
        await db.scalars(
            select(ActionPlan)
            .options(selectinload(ActionPlan.steps))
            .where(ActionPlan.user_id == user_id)
            .order_by(ActionPlan.created_at.desc())
        )
    ).all()
    return [ActionPlanRead.model_validate(plan) for plan in rows]


async def get_action_plan(
    db: AsyncSession,
    user_id: uuid.UUID,
    plan_id: uuid.UUID,
) -> ActionPlanRead:
    """Fetch a single user-owned action plan."""
    plan = await db.scalar(
        select(ActionPlan)
        .options(selectinload(ActionPlan.steps))
        .where(ActionPlan.id == plan_id, ActionPlan.user_id == user_id)
    )
    if plan is None:
        raise AppException(
            message="Action plan not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="action_plan_not_found",
        )
    return ActionPlanRead.model_validate(plan)


async def execute_action_step(
    db: AsyncSession,
    user_id: uuid.UUID,
    plan_id: uuid.UUID,
    step_id: uuid.UUID,
) -> ActionPlanStepExecutionResponse:
    """Record explicit HITL approval for a step with duplicate prevention and zero external transfers."""
    plan = await db.scalar(
        select(ActionPlan)
        .options(selectinload(ActionPlan.steps))
        .where(ActionPlan.id == plan_id, ActionPlan.user_id == user_id)
        .with_for_update()
    )
    if plan is None:
        raise AppException(
            message="Action plan not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="action_plan_not_found",
        )

    step = await db.scalar(
        select(ActionPlanStep)
        .where(ActionPlanStep.id == step_id, ActionPlanStep.plan_id == plan.id)
        .with_for_update()
    )
    if step is None:
        raise AppException(
            message="Action plan step not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="action_step_not_found",
        )

    if step.status == "executed":
        raise AppException(
            message="This action plan step has already been executed.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="step_already_executed",
        )
    if step.status == "dismissed":
        raise AppException(
            message="Dismissed action plan steps cannot be executed.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="step_already_dismissed",
        )

    execution_mode, is_manual_required, message = await validate_step_execution_policy(
        db,
        user_id=user_id,
        plan=plan,
        step=step,
    )

    now = datetime.now(UTC)
    step.status = "executed"
    step.executed_at = now
    step.execution_key = f"{plan.id}:{step.id}"

    record_audit_event(
        db,
        user_id=user_id,
        event_type="action_step_executed",
        entity_type="action_plan_step",
        entity_id=step.id,
        payload={
            "plan_id": str(plan.id),
            "action_type": step.action_type,
            "execution_mode": execution_mode,
            "estimated_saving": str(step.estimated_saving),
            "realized_saving": "0.00",
        },
    )

    await db.flush()
    await db.refresh(plan, attribute_names=["steps"])
    plan.status = _compute_plan_status(plan.steps)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppException(
            message="This action plan step has already been executed.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="step_already_executed",
        ) from exc

    await db.refresh(step)
    return ActionPlanStepExecutionResponse(
        plan_id=plan.id,
        plan_status=plan.status,  # type: ignore[arg-type]
        step=ActionPlanStepRead.model_validate(step),
        execution_mode=execution_mode,  # type: ignore[arg-type]
        manual_action_required=is_manual_required,
        message=message,
        estimated_saving=step.estimated_saving,
        realized_saving=Decimal("0.00"),
    )


async def dismiss_action_step(
    db: AsyncSession,
    user_id: uuid.UUID,
    plan_id: uuid.UUID,
    step_id: uuid.UUID,
) -> ActionPlanRead:
    """Dismiss a pending action plan step atomically."""
    plan = await db.scalar(
        select(ActionPlan)
        .options(selectinload(ActionPlan.steps))
        .where(ActionPlan.id == plan_id, ActionPlan.user_id == user_id)
        .with_for_update()
    )
    if plan is None:
        raise AppException(
            message="Action plan not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="action_plan_not_found",
        )

    step = await db.scalar(
        select(ActionPlanStep)
        .where(ActionPlanStep.id == step_id, ActionPlanStep.plan_id == plan.id)
        .with_for_update()
    )
    if step is None:
        raise AppException(
            message="Action plan step not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="action_step_not_found",
        )

    if step.status == "executed":
        raise AppException(
            message="Executed steps cannot be dismissed.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="step_already_executed",
        )
    if step.status == "dismissed":
        raise AppException(
            message="This action plan step has already been dismissed.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="step_already_dismissed",
        )

    step.status = "dismissed"
    record_audit_event(
        db,
        user_id=user_id,
        event_type="action_step_dismissed",
        entity_type="action_plan_step",
        entity_id=step.id,
        payload={"plan_id": str(plan.id), "action_type": step.action_type},
    )

    await db.flush()
    await db.refresh(plan, attribute_names=["steps"])
    plan.status = _compute_plan_status(plan.steps)
    await db.commit()
    await db.refresh(plan, attribute_names=["steps"])
    return ActionPlanRead.model_validate(plan)
