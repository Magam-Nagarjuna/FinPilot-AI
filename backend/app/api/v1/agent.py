"""LangGraph Financial Action Agent REST endpoints."""

import uuid

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user, rate_limit_agent
from app.models.user import User
from app.schemas.intelligence import (
    AgentRunApproveRequest,
    AgentRunCancelRequest,
    AgentRunCreate,
    AgentRunRead,
    AgentRunRejectRequest,
    AgentRunReviseRequest,
)
from app.services import agent_service
from app.services.agent_service import AgentRuntimeContext, get_agent_runtime_context

router = APIRouter(prefix="/agent", tags=["AI Financial Action Agent"])


@router.post(
    "/runs",
    response_model=AgentRunRead,
    status_code=status.HTTP_201_CREATED,
    summary="Launch a LangGraph Financial Action Agent workflow",
)
async def create_agent_run(
    payload: AgentRunCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(rate_limit_agent),
    db: AsyncSession = Depends(get_db),
    runtime: AgentRuntimeContext = Depends(get_agent_runtime_context),
) -> AgentRunRead:
    return await agent_service.start_agent_run(
        db,
        user_id=current_user.id,
        payload=payload,
        runtime=runtime,
        header_idempotency_key=idempotency_key,
    )


@router.get(
    "/runs",
    response_model=list[AgentRunRead],
    summary="List LangGraph agent workflow runs for the current user",
)
async def list_agent_runs(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[AgentRunRead]:
    return await agent_service.list_agent_runs(db, current_user.id)


@router.get(
    "/runs/{run_id}",
    response_model=AgentRunRead,
    summary="Retrieve details and state of a LangGraph agent run",
)
async def get_agent_run(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> AgentRunRead:
    return await agent_service.get_agent_run(db, user_id=current_user.id, run_id=run_id)


@router.post(
    "/runs/{run_id}/approve",
    response_model=AgentRunRead,
    summary="Approve selected steps and resume an interrupted agent workflow",
)
async def approve_agent_run(
    run_id: uuid.UUID,
    payload: AgentRunApproveRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(rate_limit_agent),
    db: AsyncSession = Depends(get_db),
    runtime: AgentRuntimeContext = Depends(get_agent_runtime_context),
) -> AgentRunRead:
    return await agent_service.approve_agent_run(
        db,
        user_id=current_user.id,
        run_id=run_id,
        payload=payload,
        runtime=runtime,
        header_idempotency_key=idempotency_key,
    )


@router.post(
    "/runs/{run_id}/reject",
    response_model=AgentRunRead,
    summary="Reject an interrupted agent plan cleanly",
)
async def reject_agent_run(
    run_id: uuid.UUID,
    payload: AgentRunRejectRequest,
    current_user: User = Depends(rate_limit_agent),
    db: AsyncSession = Depends(get_db),
    runtime: AgentRuntimeContext = Depends(get_agent_runtime_context),
) -> AgentRunRead:
    return await agent_service.reject_agent_run(
        db,
        user_id=current_user.id,
        run_id=run_id,
        payload=payload,
        runtime=runtime,
    )


@router.post(
    "/runs/{run_id}/revise",
    response_model=AgentRunRead,
    summary="Revise an interrupted plan with explicit feedback",
)
async def revise_agent_run(
    run_id: uuid.UUID,
    payload: AgentRunReviseRequest,
    current_user: User = Depends(rate_limit_agent),
    db: AsyncSession = Depends(get_db),
    runtime: AgentRuntimeContext = Depends(get_agent_runtime_context),
) -> AgentRunRead:
    return await agent_service.revise_agent_run(
        db,
        user_id=current_user.id,
        run_id=run_id,
        payload=payload,
        runtime=runtime,
    )


@router.post(
    "/runs/{run_id}/cancel",
    response_model=AgentRunRead,
    summary="Cancel an interrupted agent workflow",
)
async def cancel_agent_run(
    run_id: uuid.UUID,
    payload: AgentRunCancelRequest,
    current_user: User = Depends(rate_limit_agent),
    db: AsyncSession = Depends(get_db),
    runtime: AgentRuntimeContext = Depends(get_agent_runtime_context),
) -> AgentRunRead:
    return await agent_service.cancel_agent_run(
        db,
        user_id=current_user.id,
        run_id=run_id,
        payload=payload,
        runtime=runtime,
    )
