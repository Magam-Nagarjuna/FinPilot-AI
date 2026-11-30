"""Financial Accounts service enforcing user isolation and balance integrity."""

from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.finance import FinancialAccount, GoalContribution, Transaction
from app.schemas.finance import (
    FinancialAccountCreate,
    FinancialAccountRead,
    FinancialAccountUpdate,
)
from app.services.audit_service import record_audit_event


async def list_accounts(db: AsyncSession, user_id: uuid.UUID) -> list[FinancialAccountRead]:
    """Return all financial accounts owned by the authenticated user."""
    rows = (
        await db.scalars(
            select(FinancialAccount)
            .where(FinancialAccount.user_id == user_id)
            .order_by(FinancialAccount.created_at.asc())
        )
    ).all()
    return [FinancialAccountRead.model_validate(acc) for acc in rows]


async def get_account(
    db: AsyncSession,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
) -> FinancialAccountRead:
    """Fetch a single financial account scoped strictly to user_id."""
    account = await db.scalar(
        select(FinancialAccount).where(
            FinancialAccount.id == account_id,
            FinancialAccount.user_id == user_id,
        )
    )
    if account is None:
        raise AppException(
            message="Financial account not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="account_not_found",
        )
    return FinancialAccountRead.model_validate(account)


async def create_account(
    db: AsyncSession,
    user_id: uuid.UUID,
    payload: FinancialAccountCreate,
) -> FinancialAccountRead:
    """Create a financial account owned by the authenticated user."""
    existing = await db.scalar(
        select(FinancialAccount).where(
            FinancialAccount.user_id == user_id,
            FinancialAccount.name == payload.name.strip(),
        )
    )
    if existing is not None:
        raise AppException(
            message="An account with this name already exists.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="duplicate_account_name",
        )

    account = FinancialAccount(
        user_id=user_id,
        name=payload.name.strip(),
        account_type=payload.account_type,
        currency=payload.currency.upper(),
        current_balance=payload.current_balance,
        is_demo=False,
    )
    db.add(account)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppException(
            message="Unable to create financial account due to conflicting account data.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="duplicate_account_name",
        ) from exc

    record_audit_event(
        db,
        user_id=user_id,
        event_type="account_created",
        entity_type="financial_account",
        entity_id=account.id,
        payload={"name": account.name, "account_type": account.account_type},
    )
    await db.commit()
    await db.refresh(account)
    return FinancialAccountRead.model_validate(account)


async def update_account(
    db: AsyncSession,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    payload: FinancialAccountUpdate,
) -> FinancialAccountRead:
    """Update allowed metadata on a user's financial account (never balance)."""
    account = await db.scalar(
        select(FinancialAccount)
        .where(
            FinancialAccount.id == account_id,
            FinancialAccount.user_id == user_id,
        )
        .with_for_update()
    )
    if account is None:
        raise AppException(
            message="Financial account not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="account_not_found",
        )

    if payload.name is not None:
        new_name = payload.name.strip()
        if new_name != account.name:
            conflict = await db.scalar(
                select(FinancialAccount).where(
                    FinancialAccount.user_id == user_id,
                    FinancialAccount.name == new_name,
                    FinancialAccount.id != account_id,
                )
            )
            if conflict is not None:
                raise AppException(
                    message="An account with this name already exists.",
                    status_code=status.HTTP_409_CONFLICT,
                    error_code="duplicate_account_name",
                )
            account.name = new_name

    if payload.account_type is not None:
        account.account_type = payload.account_type

    record_audit_event(
        db,
        user_id=user_id,
        event_type="account_updated",
        entity_type="financial_account",
        entity_id=account.id,
        payload={"name": account.name, "account_type": account.account_type},
    )
    await db.commit()
    await db.refresh(account)
    return FinancialAccountRead.model_validate(account)


async def delete_account(
    db: AsyncSession,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
) -> None:
    """Delete an account only if it has no associated transactions or contributions."""
    account = await db.scalar(
        select(FinancialAccount)
        .where(
            FinancialAccount.id == account_id,
            FinancialAccount.user_id == user_id,
        )
        .with_for_update()
    )
    if account is None:
        raise AppException(
            message="Financial account not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="account_not_found",
        )

    has_tx = await db.scalar(
        select(exists().where(Transaction.account_id == account_id, Transaction.user_id == user_id))
    )
    has_contrib = await db.scalar(
        select(
            exists().where(
                GoalContribution.account_id == account_id,
                GoalContribution.user_id == user_id,
            )
        )
    )
    if has_tx or has_contrib:
        raise AppException(
            message="Accounts with existing financial history cannot be deleted.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="account_has_history",
        )

    record_audit_event(
        db,
        user_id=user_id,
        event_type="account_deleted",
        entity_type="financial_account",
        entity_id=account.id,
        payload={"name": account.name},
    )
    await db.delete(account)
    await db.commit()
