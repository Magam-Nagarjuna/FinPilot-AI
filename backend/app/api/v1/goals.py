"""Savings Goals & Contributions REST endpoints."""

import uuid

from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user
from app.models.user import User
from app.schemas.finance import (
    GoalContributionCreate,
    GoalContributionRead,
    GoalContributionResult,
    SavingsGoalCreate,
    SavingsGoalRead,
    SavingsGoalUpdate,
)
from app.services import goal_service

router = APIRouter(prefix="/goals", tags=["Savings Goals"])


@router.get("", response_model=list[SavingsGoalRead], summary="List savings goals")
async def list_goals(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[SavingsGoalRead]:
    return await goal_service.list_goals(db, current_user.id)


@router.get("/{goal_id}", response_model=SavingsGoalRead, summary="Get savings goal details")
async def get_goal(
    goal_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SavingsGoalRead:
    return await goal_service.get_goal(db, current_user.id, goal_id)


@router.post(
    "",
    response_model=SavingsGoalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a savings goal",
)
async def create_goal(
    payload: SavingsGoalCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SavingsGoalRead:
    return await goal_service.create_goal(db, current_user.id, payload)


@router.patch("/{goal_id}", response_model=SavingsGoalRead, summary="Update a savings goal")
async def update_goal(
    goal_id: uuid.UUID,
    payload: SavingsGoalUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SavingsGoalRead:
    return await goal_service.update_goal(db, current_user.id, goal_id, payload)


@router.delete(
    "/{goal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unfunded savings goal",
)
async def delete_goal(
    goal_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await goal_service.delete_goal(db, current_user.id, goal_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{goal_id}/contribute",
    response_model=GoalContributionResult,
    status_code=status.HTTP_201_CREATED,
    summary="Atomically contribute funds from an account to a savings goal",
)
async def contribute_to_goal(
    goal_id: uuid.UUID,
    payload: GoalContributionCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> GoalContributionResult:
    return await goal_service.contribute_to_goal(
        db,
        current_user.id,
        goal_id,
        payload,
        header_idempotency_key=idempotency_key,
    )


@router.get(
    "/{goal_id}/contributions",
    response_model=list[GoalContributionRead],
    summary="List contributions for a savings goal",
)
async def list_contributions(
    goal_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[GoalContributionRead]:
    return await goal_service.list_contributions(db, current_user.id, goal_id)
