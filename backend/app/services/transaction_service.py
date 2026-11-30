"""Transactions service with atomic balance reconciliation, locking, and rule-based sentinel."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import status
from sqlalchemy import asc, desc, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.finance import FinancialAccount, GoalContribution, Transaction
from app.schemas.finance import (
    TransactionCreate,
    TransactionListResponse,
    TransactionRead,
    TransactionUpdate,
)
from app.ml.model_manager import ml_model_manager
from app.services.alert_service import evaluate_transaction_alerts
from app.services.audit_service import record_audit_event


def _to_transaction_read(tx: Transaction, account_name: str | None = None) -> TransactionRead:
    return TransactionRead(
        id=tx.id,
        user_id=tx.user_id,
        account_id=tx.account_id,
        account_name=account_name,
        title=tx.title,
        category=tx.category,  # type: ignore[arg-type]
        amount=tx.amount,
        type=tx.type,  # type: ignore[arg-type]
        occurred_on=tx.occurred_on,
        status=tx.status,  # type: ignore[arg-type]
        is_anomaly=tx.is_anomaly,
        anomaly_score=tx.anomaly_score,
        anomaly_reason=tx.anomaly_reason,
        is_demo=tx.is_demo,
        created_at=tx.created_at,
    )


async def _evaluate_rule_anomaly(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    category: str,
    amount: Decimal,
    tx_type: str,
    exclude_tx_id: uuid.UUID | None = None,
) -> tuple[bool, float | None, str | None]:
    """Apply deterministic rule-based outlier checks (no ML in Phase 6)."""
    if tx_type != "expense":
        return False, None, None

    if category == "Food & Dining" and amount > Decimal("1200.00"):
        return True, 0.85, "High single dining expenditure (> ₹1,200)"
    if category == "Shopping" and amount > Decimal("4000.00"):
        return True, 0.80, "Significant shopping expenditure flagged for review"

    filters = [
        Transaction.user_id == user_id,
        Transaction.category == category,
        Transaction.type == "expense",
    ]
    if exclude_tx_id is not None:
        filters.append(Transaction.id != exclude_tx_id)

    stats = (
        await db.execute(
            select(func.count(Transaction.id), func.avg(Transaction.amount)).where(*filters)
        )
    ).one()
    prior_count = int(stats[0] or 0)
    prior_avg = Decimal(str(stats[1])) if stats[1] is not None else Decimal("0.00")

    if prior_count >= 3 and prior_avg > Decimal("0.00") and amount > prior_avg * Decimal("2.50"):
        return True, 0.78, f"Exceeds 2.5x your average {category} expense"

    return False, None, None


async def _ensure_not_goal_transfer(db: AsyncSession, user_id: uuid.UUID, tx_id: uuid.UUID) -> None:
    """Protect transactions tied to GoalContribution from independent mutation/deletion."""
    is_linked = await db.scalar(
        select(
            exists().where(
                GoalContribution.transaction_id == tx_id,
                GoalContribution.user_id == user_id,
            )
        )
    )
    if is_linked:
        raise AppException(
            message="Transactions associated with savings goal contributions cannot be modified or deleted independently.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="goal_transfer_protected",
        )


async def _lock_accounts_ordered(
    db: AsyncSession,
    user_id: uuid.UUID,
    account_ids: list[uuid.UUID],
) -> dict[uuid.UUID, FinancialAccount]:
    """Lock distinct user-owned accounts in deterministic UUID order to prevent deadlocks."""
    unique_ids = sorted(set(account_ids))
    accounts: dict[uuid.UUID, FinancialAccount] = {}
    for acc_id in unique_ids:
        acc = await db.scalar(
            select(FinancialAccount)
            .where(
                FinancialAccount.id == acc_id,
                FinancialAccount.user_id == user_id,
            )
            .with_for_update()
        )
        if acc is None:
            raise AppException(
                message="Financial account not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="account_not_found",
            )
        accounts[acc_id] = acc
    return accounts


async def list_transactions(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    search: str | None = None,
    category: str | None = None,
    account_id: uuid.UUID | None = None,
    tx_type: Literal["income", "expense"] | None = None,
    is_anomaly: bool | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    sort_by: Literal["occurred_on", "amount", "created_at"] = "occurred_on",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: int = 20,
    offset: int = 0,
) -> TransactionListResponse:
    """List user transactions with filtering, search, sorting, and pagination."""
    conditions = [Transaction.user_id == user_id]
    if search:
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                Transaction.title.ilike(pattern),
                Transaction.category.ilike(pattern),
            )
        )
    if category is not None:
        conditions.append(Transaction.category == category)
    if account_id is not None:
        conditions.append(Transaction.account_id == account_id)
    if tx_type is not None:
        conditions.append(Transaction.type == tx_type)
    if is_anomaly is not None:
        conditions.append(Transaction.is_anomaly.is_(is_anomaly))
    if start_date is not None:
        conditions.append(Transaction.occurred_on >= start_date)
    if end_date is not None:
        conditions.append(Transaction.occurred_on <= end_date)

    total = int(
        await db.scalar(select(func.count()).select_from(Transaction).where(*conditions)) or 0
    )

    sort_col = {
        "occurred_on": Transaction.occurred_on,
        "amount": Transaction.amount,
        "created_at": Transaction.created_at,
    }[sort_by]
    order_expr = asc(sort_col) if sort_order == "asc" else desc(sort_col)

    stmt = (
        select(Transaction, FinancialAccount.name)
        .join(FinancialAccount, Transaction.account_id == FinancialAccount.id)
        .where(*conditions)
        .order_by(order_expr, Transaction.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await db.execute(stmt)).all()
    items = [_to_transaction_read(tx, account_name) for tx, account_name in rows]
    return TransactionListResponse(items=items, total=total, limit=limit, offset=offset)


async def get_transaction(
    db: AsyncSession,
    user_id: uuid.UUID,
    tx_id: uuid.UUID,
) -> TransactionRead:
    """Fetch a single user-owned transaction."""
    row = (
        await db.execute(
            select(Transaction, FinancialAccount.name)
            .join(FinancialAccount, Transaction.account_id == FinancialAccount.id)
            .where(Transaction.id == tx_id, Transaction.user_id == user_id)
        )
    ).first()
    if row is None:
        raise AppException(
            message="Transaction not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="transaction_not_found",
        )
    tx, account_name = row
    return _to_transaction_read(tx, account_name)


async def create_transaction(
    db: AsyncSession,
    user_id: uuid.UUID,
    payload: TransactionCreate,
) -> TransactionRead:
    """Create a transaction and atomically update the source/target account balance."""
    accounts = await _lock_accounts_ordered(db, user_id, [payload.account_id])
    account = accounts[payload.account_id]

    if payload.type == "expense":
        if account.current_balance < payload.amount:
            raise AppException(
                message="Insufficient account balance for this expense.",
                status_code=status.HTTP_409_CONFLICT,
                error_code="insufficient_balance",
            )
        account.current_balance = account.current_balance - payload.amount
    else:
        account.current_balance = account.current_balance + payload.amount

    is_anomaly, anomaly_score, anomaly_reason = await _evaluate_rule_anomaly(
        db,
        user_id=user_id,
        category=payload.category,
        amount=payload.amount,
        tx_type=payload.type,
    )

    tx = Transaction(
        user_id=user_id,
        account_id=account.id,
        title=payload.title.strip(),
        category=payload.category,
        amount=payload.amount,
        type=payload.type,
        occurred_on=payload.occurred_on,
        status="flagged" if is_anomaly and payload.status == "completed" else payload.status,
        is_anomaly=is_anomaly,
        anomaly_score=anomaly_score,
        anomaly_reason=anomaly_reason,
        is_demo=False,
    )
    db.add(tx)
    await db.flush()

    record_audit_event(
        db,
        user_id=user_id,
        event_type="transaction_created",
        entity_type="transaction",
        entity_id=tx.id,
        payload={
            "account_id": str(account.id),
            "amount": str(tx.amount),
            "type": tx.type,
            "is_anomaly": tx.is_anomaly,
        },
    )
    await evaluate_transaction_alerts(db, user_id=user_id, tx=tx, account=account)
    await db.commit()
    ml_model_manager.invalidate_user_models(user_id)
    await db.refresh(tx)
    return _to_transaction_read(tx, account.name)


async def update_transaction(
    db: AsyncSession,
    user_id: uuid.UUID,
    tx_id: uuid.UUID,
    payload: TransactionUpdate,
) -> TransactionRead:
    """Update a transaction atomically with full balance reversal and reconciliation."""
    tx = await db.scalar(
        select(Transaction)
        .where(Transaction.id == tx_id, Transaction.user_id == user_id)
        .with_for_update()
    )
    if tx is None:
        raise AppException(
            message="Transaction not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="transaction_not_found",
        )

    await _ensure_not_goal_transfer(db, user_id, tx.id)

    target_account_id = payload.account_id or tx.account_id
    accounts = await _lock_accounts_ordered(db, user_id, [tx.account_id, target_account_id])
    old_account = accounts[tx.account_id]
    new_account = accounts[target_account_id]

    # Step 1: Reverse original transaction effect on old account
    if tx.type == "income":
        if old_account.current_balance < tx.amount:
            raise AppException(
                message="Reversing original income transaction would overdraw the account.",
                status_code=status.HTTP_409_CONFLICT,
                error_code="reversal_would_overdraw",
            )
        old_account.current_balance = old_account.current_balance - tx.amount
    else:
        old_account.current_balance = old_account.current_balance + tx.amount

    # Step 2: Apply updated transaction effect on target account
    new_amount = payload.amount if payload.amount is not None else tx.amount
    new_type = payload.type if payload.type is not None else tx.type
    new_category = payload.category if payload.category is not None else tx.category

    if new_type == "expense":
        if new_account.current_balance < new_amount:
            raise AppException(
                message="Insufficient balance on target account for updated expense.",
                status_code=status.HTTP_409_CONFLICT,
                error_code="insufficient_balance",
            )
        new_account.current_balance = new_account.current_balance - new_amount
    else:
        new_account.current_balance = new_account.current_balance + new_amount

    if payload.title is not None:
        tx.title = payload.title.strip()
    tx.account_id = new_account.id
    tx.category = new_category
    tx.amount = new_amount
    tx.type = new_type
    if payload.occurred_on is not None:
        tx.occurred_on = payload.occurred_on
    if payload.status is not None:
        tx.status = payload.status

    is_anomaly, anomaly_score, anomaly_reason = await _evaluate_rule_anomaly(
        db,
        user_id=user_id,
        category=tx.category,
        amount=tx.amount,
        tx_type=tx.type,
        exclude_tx_id=tx.id,
    )
    tx.is_anomaly = is_anomaly
    tx.anomaly_score = anomaly_score
    tx.anomaly_reason = anomaly_reason

    record_audit_event(
        db,
        user_id=user_id,
        event_type="transaction_updated",
        entity_type="transaction",
        entity_id=tx.id,
        payload={
            "account_id": str(new_account.id),
            "amount": str(tx.amount),
            "type": tx.type,
        },
    )
    await evaluate_transaction_alerts(db, user_id=user_id, tx=tx, account=new_account)
    await db.commit()
    ml_model_manager.invalidate_user_models(user_id)
    await db.refresh(tx)
    return _to_transaction_read(tx, new_account.name)


async def delete_transaction(
    db: AsyncSession,
    user_id: uuid.UUID,
    tx_id: uuid.UUID,
) -> None:
    """Delete a non-goal-transfer transaction and atomically reconcile account balance."""
    tx = await db.scalar(
        select(Transaction)
        .where(Transaction.id == tx_id, Transaction.user_id == user_id)
        .with_for_update()
    )
    if tx is None:
        raise AppException(
            message="Transaction not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="transaction_not_found",
        )

    await _ensure_not_goal_transfer(db, user_id, tx.id)

    accounts = await _lock_accounts_ordered(db, user_id, [tx.account_id])
    account = accounts[tx.account_id]

    if tx.type == "income":
        if account.current_balance < tx.amount:
            raise AppException(
                message="Deleting this income transaction would result in a negative account balance.",
                status_code=status.HTTP_409_CONFLICT,
                error_code="reversal_would_overdraw",
            )
        account.current_balance = account.current_balance - tx.amount
    else:
        account.current_balance = account.current_balance + tx.amount

    record_audit_event(
        db,
        user_id=user_id,
        event_type="transaction_deleted",
        entity_type="transaction",
        entity_id=tx.id,
        payload={"account_id": str(account.id), "amount": str(tx.amount), "type": tx.type},
    )
    await db.delete(tx)
    await db.commit()
    ml_model_manager.invalidate_user_models(user_id)
