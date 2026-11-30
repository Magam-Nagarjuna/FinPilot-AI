"""Savings Goals service with atomic contributions, ledger entries, and overdraft protection."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.finance import FinancialAccount, GoalContribution, SavingsGoal, Transaction
from app.models.intelligence import AuditLog
from app.schemas.finance import (
    GoalContributionCreate,
    GoalContributionRead,
    GoalContributionResult,
    SavingsGoalCreate,
    SavingsGoalRead,
    SavingsGoalUpdate,
    TransactionRead,
)
from app.ml.model_manager import ml_model_manager
from app.services.alert_service import evaluate_goal_alerts
from app.services.audit_service import record_audit_event


def _to_goal_read(goal: SavingsGoal) -> SavingsGoalRead:
    pct = 0
    if goal.target_amount > Decimal("0"):
        pct = min(100, int((goal.current_amount / goal.target_amount) * 100))
    return SavingsGoalRead(
        id=goal.id,
        user_id=goal.user_id,
        name=goal.name,
        target_amount=goal.target_amount,
        current_amount=goal.current_amount,
        deadline=goal.deadline,
        category=goal.category,
        icon=goal.icon,
        color=goal.color,
        monthly_contribution_target=goal.monthly_contribution_target,
        progress_percent=pct,
        is_demo=goal.is_demo,
        created_at=goal.created_at,
    )


async def list_goals(db: AsyncSession, user_id: uuid.UUID) -> list[SavingsGoalRead]:
    """List all savings goals owned by the authenticated user."""
    rows = (
        await db.scalars(
            select(SavingsGoal)
            .where(SavingsGoal.user_id == user_id)
            .order_by(SavingsGoal.deadline.asc(), SavingsGoal.created_at.desc())
        )
    ).all()
    return [_to_goal_read(goal) for goal in rows]


async def get_goal(
    db: AsyncSession,
    user_id: uuid.UUID,
    goal_id: uuid.UUID,
) -> SavingsGoalRead:
    """Fetch a single savings goal scoped to the authenticated user."""
    goal = await db.scalar(
        select(SavingsGoal).where(
            SavingsGoal.id == goal_id,
            SavingsGoal.user_id == user_id,
        )
    )
    if goal is None:
        raise AppException(
            message="Savings goal not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="goal_not_found",
        )
    return _to_goal_read(goal)


async def create_goal(
    db: AsyncSession,
    user_id: uuid.UUID,
    payload: SavingsGoalCreate,
) -> SavingsGoalRead:
    """Create a new savings goal for the authenticated user."""
    goal = SavingsGoal(
        user_id=user_id,
        name=payload.name.strip(),
        target_amount=payload.target_amount,
        current_amount=Decimal("0.00"),
        deadline=payload.deadline,
        category=payload.category.strip(),
        icon=payload.icon.strip(),
        color=payload.color.strip(),
        monthly_contribution_target=payload.monthly_contribution_target,
        is_demo=False,
    )
    db.add(goal)
    await db.flush()

    record_audit_event(
        db,
        user_id=user_id,
        event_type="goal_created",
        entity_type="savings_goal",
        entity_id=goal.id,
        payload={"name": goal.name, "target_amount": str(goal.target_amount)},
    )
    await evaluate_goal_alerts(db, user_id=user_id, goal=goal)
    await db.commit()
    ml_model_manager.invalidate_user_models(user_id)
    await db.refresh(goal)
    return _to_goal_read(goal)


async def update_goal(
    db: AsyncSession,
    user_id: uuid.UUID,
    goal_id: uuid.UUID,
    payload: SavingsGoalUpdate,
) -> SavingsGoalRead:
    """Update savings goal metadata scoped to the authenticated user."""
    goal = await db.scalar(
        select(SavingsGoal)
        .where(SavingsGoal.id == goal_id, SavingsGoal.user_id == user_id)
        .with_for_update()
    )
    if goal is None:
        raise AppException(
            message="Savings goal not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="goal_not_found",
        )

    if payload.name is not None:
        goal.name = payload.name.strip()
    if payload.target_amount is not None:
        goal.target_amount = payload.target_amount
    if payload.deadline is not None:
        goal.deadline = payload.deadline
    if payload.category is not None:
        goal.category = payload.category.strip()
    if payload.icon is not None:
        goal.icon = payload.icon.strip()
    if payload.color is not None:
        goal.color = payload.color.strip()
    if payload.monthly_contribution_target is not None:
        goal.monthly_contribution_target = payload.monthly_contribution_target

    record_audit_event(
        db,
        user_id=user_id,
        event_type="goal_updated",
        entity_type="savings_goal",
        entity_id=goal.id,
        payload={"name": goal.name, "target_amount": str(goal.target_amount)},
    )
    await evaluate_goal_alerts(db, user_id=user_id, goal=goal)
    await db.commit()
    ml_model_manager.invalidate_user_models(user_id)
    await db.refresh(goal)
    return _to_goal_read(goal)


async def delete_goal(
    db: AsyncSession,
    user_id: uuid.UUID,
    goal_id: uuid.UUID,
) -> None:
    """Delete an unfunded savings goal; block deletion if funded."""
    goal = await db.scalar(
        select(SavingsGoal)
        .where(SavingsGoal.id == goal_id, SavingsGoal.user_id == user_id)
        .with_for_update()
    )
    if goal is None:
        raise AppException(
            message="Savings goal not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="goal_not_found",
        )

    if goal.current_amount > Decimal("0.00"):
        raise AppException(
            message="Funded savings goals cannot be deleted without withdrawing funds first.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="funded_goal_cannot_be_deleted",
        )

    record_audit_event(
        db,
        user_id=user_id,
        event_type="goal_deleted",
        entity_type="savings_goal",
        entity_id=goal.id,
        payload={"name": goal.name},
    )
    await db.delete(goal)
    await db.commit()
    ml_model_manager.invalidate_user_models(user_id)


async def list_contributions(
    db: AsyncSession,
    user_id: uuid.UUID,
    goal_id: uuid.UUID,
) -> list[GoalContributionRead]:
    """List contribution history for a user-owned savings goal."""
    goal_exists = await db.scalar(
        select(SavingsGoal.id).where(
            SavingsGoal.id == goal_id,
            SavingsGoal.user_id == user_id,
        )
    )
    if goal_exists is None:
        raise AppException(
            message="Savings goal not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="goal_not_found",
        )

    rows = (
        await db.scalars(
            select(GoalContribution)
            .where(
                GoalContribution.goal_id == goal_id,
                GoalContribution.user_id == user_id,
            )
            .order_by(GoalContribution.contributed_at.desc())
        )
    ).all()
    return [GoalContributionRead.model_validate(c) for c in rows]


async def contribute_to_goal(
    db: AsyncSession,
    user_id: uuid.UUID,
    goal_id: uuid.UUID,
    payload: GoalContributionCreate,
    *,
    header_idempotency_key: str | None = None,
) -> GoalContributionResult:
    """Atomically transfer funds from a source account into a savings goal with ledger entry."""
    if payload.account_id is None:
        raise AppException(
            message="Source accountId is required for goal contributions.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="account_id_required",
        )

    goal = await db.scalar(
        select(SavingsGoal)
        .where(SavingsGoal.id == goal_id, SavingsGoal.user_id == user_id)
        .with_for_update()
    )
    if goal is None:
        raise AppException(
            message="Savings goal not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="goal_not_found",
        )

    account = await db.scalar(
        select(FinancialAccount)
        .where(
            FinancialAccount.id == payload.account_id,
            FinancialAccount.user_id == user_id,
        )
        .with_for_update()
    )
    if account is None:
        raise AppException(
            message="Source financial account not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="account_not_found",
        )

    idempotency_key = (payload.idempotency_key or header_idempotency_key or "").strip() or None
    if idempotency_key is not None:
        prior_logs = (
            await db.scalars(
                select(AuditLog).where(
                    AuditLog.user_id == user_id,
                    AuditLog.event_type == "goal_contribution",
                    AuditLog.entity_id == goal.id,
                )
            )
        ).all()
        for entry in prior_logs:
            if entry.payload and entry.payload.get("idempotency_key") == idempotency_key:
                raise AppException(
                    message="Duplicate goal contribution detected.",
                    status_code=status.HTTP_409_CONFLICT,
                    error_code="duplicate_contribution",
                )

    if account.current_balance < payload.amount:
        raise AppException(
            message="Insufficient account balance for this goal contribution.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="insufficient_balance",
        )

    account.current_balance = account.current_balance - payload.amount
    goal.current_amount = goal.current_amount + payload.amount

    ledger_tx = Transaction(
        user_id=user_id,
        account_id=account.id,
        title=f"Goal Transfer: {goal.name}",
        category="Investments",
        amount=payload.amount,
        type="expense",
        occurred_on=date.today(),
        status="completed",
        is_anomaly=False,
        is_demo=False,
    )
    db.add(ledger_tx)
    await db.flush()

    contribution = GoalContribution(
        user_id=user_id,
        goal_id=goal.id,
        account_id=account.id,
        transaction_id=ledger_tx.id,
        amount=payload.amount,
        note=payload.note.strip() if payload.note else None,
    )
    db.add(contribution)
    await db.flush()

    record_audit_event(
        db,
        user_id=user_id,
        event_type="goal_contribution",
        entity_type="savings_goal",
        entity_id=goal.id,
        payload={
            "contribution_id": str(contribution.id),
            "account_id": str(account.id),
            "transaction_id": str(ledger_tx.id),
            "amount": str(payload.amount),
            "idempotency_key": idempotency_key,
        },
    )
    await evaluate_goal_alerts(db, user_id=user_id, goal=goal, account=account)
    await db.commit()
    ml_model_manager.invalidate_user_models(user_id)
    await db.refresh(goal)
    await db.refresh(account)
    await db.refresh(contribution)
    await db.refresh(ledger_tx)

    tx_read = TransactionRead(
        id=ledger_tx.id,
        user_id=ledger_tx.user_id,
        account_id=ledger_tx.account_id,
        account_name=account.name,
        title=ledger_tx.title,
        category=ledger_tx.category,  # type: ignore[arg-type]
        amount=ledger_tx.amount,
        type=ledger_tx.type,  # type: ignore[arg-type]
        occurred_on=ledger_tx.occurred_on,
        status=ledger_tx.status,  # type: ignore[arg-type]
        is_anomaly=ledger_tx.is_anomaly,
        anomaly_score=ledger_tx.anomaly_score,
        anomaly_reason=ledger_tx.anomaly_reason,
        is_demo=ledger_tx.is_demo,
        created_at=ledger_tx.created_at,
    )

    return GoalContributionResult(
        contribution=GoalContributionRead.model_validate(contribution),
        goal=_to_goal_read(goal),
        account_balance=account.current_balance,
        transaction=tx_read,
    )
