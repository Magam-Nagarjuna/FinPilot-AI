"""Action Plans HITL REST endpoints."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user
from app.models.user import User
from app.schemas.intelligence import ActionPlanRead, ActionPlanStepExecutionResponse
from app.services import action_plan_service

router = APIRouter(prefix="/action-plans", tags=["Action Plans"])


@router.get("", response_model=list[ActionPlanRead], summary="List action plans")
async def list_action_plans(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[ActionPlanRead]:
    return await action_plan_service.list_action_plans(db, current_user.id)


@router.get("/{plan_id}", response_model=ActionPlanRead, summary="Get action plan details")
async def get_action_plan(
    plan_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ActionPlanRead:
    return await action_plan_service.get_action_plan(db, current_user.id, plan_id)


@router.post(
    "/{plan_id}/steps/{step_id}/execute",
    response_model=ActionPlanStepExecutionResponse,
    summary="Approve and execute an action plan step under HITL safeguards",
)
async def execute_step(
    plan_id: uuid.UUID,
    step_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ActionPlanStepExecutionResponse:
    return await action_plan_service.execute_action_step(db, current_user.id, plan_id, step_id)


@router.post(
    "/{plan_id}/steps/{step_id}/dismiss",
    response_model=ActionPlanRead,
    summary="Dismiss a pending action plan step",
)
async def dismiss_step(
    plan_id: uuid.UUID,
    step_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ActionPlanRead:
    return await action_plan_service.dismiss_action_step(db, current_user.id, plan_id, step_id)
