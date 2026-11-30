"""Smart Alerts service with deterministic rule evaluation and deduplication."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.finance import FinancialAccount, GoalContribution, SavingsGoal, Transaction
from app.models.intelligence import Alert
from app.schemas.intelligence import AlertRead

LOW_BALANCE_THRESHOLD = Decimal("2000.00")
APPROACHING_DEADLINE_DAYS = 14


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    if month == 12:
        return start, date(year + 1, 1, 1)
    return start, date(year, month + 1, 1)


def _prev_month_bounds(ref: date) -> tuple[date, date]:
    if ref.month == 1:
        return _month_bounds(ref.year - 1, 12)
    return _month_bounds(ref.year, ref.month - 1)


async def create_alert_if_unique(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    title: str,
    message: str,
    alert_type: str,
    action_label: str | None = None,
    action_plan_id: uuid.UUID | None = None,
    dedupe_unread_only: bool = True,
) -> Alert | None:
    """Create a deterministic alert unless a matching alert already exists."""
    conditions = [
        Alert.user_id == user_id,
        Alert.title == title,
        Alert.type == alert_type,
    ]
    if dedupe_unread_only:
        conditions.append(Alert.is_read.is_(False))

    existing = await db.scalar(select(Alert).where(*conditions))
    if existing is not None:
        return None

    alert = Alert(
        user_id=user_id,
        title=title,
        message=message,
        type=alert_type,
        is_read=False,
        action_label=action_label,
        action_plan_id=action_plan_id,
        is_demo=False,
    )
    db.add(alert)
    return alert


async def evaluate_transaction_alerts(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    tx: Transaction,
    account: FinancialAccount,
) -> None:
    """Evaluate deterministic alerts triggered by a transaction or balance change."""
    if tx.is_anomaly:
        await create_alert_if_unique(
            db,
            user_id=user_id,
            title=f"Unusual Transaction: {tx.title}",
            message=(
                f"Flagged ₹{tx.amount:,.2f} in {tx.category}. "
                f"Reason: {tx.anomaly_reason or 'Unusual transaction amount detected.'}"
            ),
            alert_type="alert",
            dedupe_unread_only=False,
        )

    if account.current_balance < LOW_BALANCE_THRESHOLD:
        await create_alert_if_unique(
            db,
            user_id=user_id,
            title=f"Low Account Balance: {account.name}",
            message=(
                f"{account.name} balance is ₹{account.current_balance:,.2f}, "
                f"below the ₹{LOW_BALANCE_THRESHOLD:,.2f} safety threshold."
            ),
            alert_type="warning",
            dedupe_unread_only=True,
        )

    if tx.type == "expense":
        today = tx.occurred_on
        cur_start, cur_end = _month_bounds(today.year, today.month)
        prev_start, prev_end = _prev_month_bounds(today)

        transfer_subq = select(GoalContribution.transaction_id).where(
            GoalContribution.user_id == user_id,
            GoalContribution.transaction_id.is_not(None),
        )

        cur_expense = await db.scalar(
            select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00"))).where(
                Transaction.user_id == user_id,
                Transaction.type == "expense",
                Transaction.occurred_on >= cur_start,
                Transaction.occurred_on < cur_end,
                Transaction.id.not_in(transfer_subq),
            )
        ) or Decimal("0.00")

        prev_expense = await db.scalar(
            select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00"))).where(
                Transaction.user_id == user_id,
                Transaction.type == "expense",
                Transaction.occurred_on >= prev_start,
                Transaction.occurred_on < prev_end,
                Transaction.id.not_in(transfer_subq),
            )
        ) or Decimal("0.00")

        cur_income = await db.scalar(
            select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00"))).where(
                Transaction.user_id == user_id,
                Transaction.type == "income",
                Transaction.occurred_on >= cur_start,
                Transaction.occurred_on < cur_end,
            )
        ) or Decimal("0.00")

        if prev_expense > Decimal("0.00") and cur_expense >= prev_expense * Decimal("1.25"):
            pct = int(((cur_expense - prev_expense) / prev_expense) * 100)
            await create_alert_if_unique(
                db,
                user_id=user_id,
                title=f"Spending Surge ({today.strftime('%b %Y')})",
                message=(
                    f"Ordinary expenses reached ₹{cur_expense:,.2f}, up {pct}% "
                    f"compared to the prior month (₹{prev_expense:,.2f})."
                ),
                alert_type="warning",
                dedupe_unread_only=True,
            )
        elif cur_income > Decimal("0.00") and cur_expense >= cur_income * Decimal("0.80"):
            pct = int((cur_expense / cur_income) * 100)
            await create_alert_if_unique(
                db,
                user_id=user_id,
                title=f"High Monthly Burn Rate ({today.strftime('%b %Y')})",
                message=(
                    f"Monthly expenses (₹{cur_expense:,.2f}) have reached {pct}% "
                    f"of recorded monthly income (₹{cur_income:,.2f})."
                ),
                alert_type="warning",
                dedupe_unread_only=True,
            )


async def evaluate_goal_alerts(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    goal: SavingsGoal,
    account: FinancialAccount | None = None,
) -> None:
    """Evaluate deterministic alerts for savings goal completion, deadlines, and low balance."""
    if goal.current_amount >= goal.target_amount:
        await create_alert_if_unique(
            db,
            user_id=user_id,
            title=f"Goal Achieved: {goal.name}",
            message=(
                f"Your savings goal '{goal.name}' reached ₹{goal.current_amount:,.2f} "
                f"of ₹{goal.target_amount:,.2f}."
            ),
            alert_type="tip",
            dedupe_unread_only=False,
        )
    else:
        days_left = (goal.deadline - date.today()).days
        if 0 <= days_left <= APPROACHING_DEADLINE_DAYS:
            remaining = goal.target_amount - goal.current_amount
            await create_alert_if_unique(
                db,
                user_id=user_id,
                title=f"Goal Deadline Approaching: {goal.name}",
                message=(
                    f"'{goal.name}' is due in {days_left} day(s) with "
                    f"₹{remaining:,.2f} remaining."
                ),
                alert_type="info",
                dedupe_unread_only=True,
            )

    if account is not None and account.current_balance < LOW_BALANCE_THRESHOLD:
        await create_alert_if_unique(
            db,
            user_id=user_id,
            title=f"Low Account Balance: {account.name}",
            message=(
                f"{account.name} balance is ₹{account.current_balance:,.2f}, "
                f"below the ₹{LOW_BALANCE_THRESHOLD:,.2f} safety threshold."
            ),
            alert_type="warning",
            dedupe_unread_only=True,
        )


async def list_alerts(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    unread_only: bool = False,
) -> list[AlertRead]:
    """Return user alerts ordered newest first."""
    stmt = select(Alert).where(Alert.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Alert.is_read.is_(False))
    stmt = stmt.order_by(Alert.created_at.desc())
    rows = (await db.scalars(stmt)).all()
    return [AlertRead.model_validate(row) for row in rows]


async def get_unread_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    """Count unread alerts for the authenticated user."""
    count = await db.scalar(
        select(func.count()).select_from(Alert).where(
            Alert.user_id == user_id,
            Alert.is_read.is_(False),
        )
    )
    return int(count or 0)


async def mark_alert_read(
    db: AsyncSession,
    user_id: uuid.UUID,
    alert_id: uuid.UUID,
) -> AlertRead:
    """Mark a single user-owned alert as read."""
    alert = await db.scalar(
        select(Alert).where(Alert.id == alert_id, Alert.user_id == user_id)
    )
    if alert is None:
        raise AppException(
            message="Alert not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="alert_not_found",
        )
    if not alert.is_read:
        alert.is_read = True
        await db.commit()
        await db.refresh(alert)
    return AlertRead.model_validate(alert)


async def mark_all_alerts_read(db: AsyncSession, user_id: uuid.UUID) -> int:
    """Mark all unread alerts for the authenticated user as read."""
    result = await db.execute(
        update(Alert)
        .where(Alert.user_id == user_id, Alert.is_read.is_(False))
        .values(is_read=True)
    )
    await db.commit()
    return int(result.rowcount or 0)
