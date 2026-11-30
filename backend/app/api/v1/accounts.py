"""Financial Accounts REST endpoints."""

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user
from app.models.user import User
from app.schemas.finance import (
    FinancialAccountCreate,
    FinancialAccountRead,
    FinancialAccountUpdate,
)
from app.services import account_service

router = APIRouter(prefix="/accounts", tags=["Financial Accounts"])


@router.get("", response_model=list[FinancialAccountRead], summary="List user accounts")
async def list_accounts(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> list[FinancialAccountRead]:
    return await account_service.list_accounts(db, current_user.id)


@router.get("/{account_id}", response_model=FinancialAccountRead, summary="Get account details")
async def get_account(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> FinancialAccountRead:
    return await account_service.get_account(db, current_user.id, account_id)


@router.post(
    "",
    response_model=FinancialAccountRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a financial account",
)
async def create_account(
    payload: FinancialAccountCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> FinancialAccountRead:
    return await account_service.create_account(db, current_user.id, payload)


@router.patch("/{account_id}", response_model=FinancialAccountRead, summary="Update account metadata")
async def update_account(
    account_id: uuid.UUID,
    payload: FinancialAccountUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> FinancialAccountRead:
    return await account_service.update_account(db, current_user.id, account_id, payload)


@router.delete(
    "/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an account without financial history",
)
async def delete_account(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await account_service.delete_account(db, current_user.id, account_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
