"""Transactions REST endpoints with filtering, pagination, and reconciliation."""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user
from app.models.user import User
from app.schemas.common import TransactionCategory
from app.schemas.finance import (
    TransactionCreate,
    TransactionListResponse,
    TransactionRead,
    TransactionUpdate,
)
from app.services import transaction_service

router = APIRouter(prefix="/transactions", tags=["Transactions"])


@router.get("", response_model=TransactionListResponse, summary="List and filter transactions")
async def list_transactions(
    search: str | None = Query(default=None, max_length=120),
    category: TransactionCategory | None = Query(default=None),
    account_id: uuid.UUID | None = Query(default=None),
    type: Literal["income", "expense"] | None = Query(default=None),
    is_anomaly: bool | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    sort_by: Literal["occurred_on", "amount", "created_at"] = Query(default="occurred_on"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> TransactionListResponse:
    return await transaction_service.list_transactions(
        db,
        current_user.id,
        search=search,
        category=category,
        account_id=account_id,
        tx_type=type,
        is_anomaly=is_anomaly,
        start_date=start_date,
        end_date=end_date,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get("/{transaction_id}", response_model=TransactionRead, summary="Get transaction details")
async def get_transaction(
    transaction_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> TransactionRead:
    return await transaction_service.get_transaction(db, current_user.id, transaction_id)


@router.post(
    "",
    response_model=TransactionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a new transaction",
)
async def create_transaction(
    payload: TransactionCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> TransactionRead:
    return await transaction_service.create_transaction(db, current_user.id, payload)


@router.patch(
    "/{transaction_id}",
    response_model=TransactionRead,
    summary="Update transaction with balance reconciliation",
)
async def update_transaction(
    transaction_id: uuid.UUID,
    payload: TransactionUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> TransactionRead:
    return await transaction_service.update_transaction(db, current_user.id, transaction_id, payload)


@router.delete(
    "/{transaction_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete transaction and reverse account balance",
)
async def delete_transaction(
    transaction_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await transaction_service.delete_transaction(db, current_user.id, transaction_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
