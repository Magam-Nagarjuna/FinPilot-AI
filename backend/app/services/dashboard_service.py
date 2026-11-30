"""Dynamic PostgreSQL dashboard & analytics calculations."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi import status
from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import AppException
from app.models.finance import FinancialAccount, GoalContribution, SavingsGoal, Transaction
from app.models.intelligence import ActionPlan
from app.schemas.finance import (
    CashflowPoint,
    CategoryBreakdownItem,
    DashboardSummaryResponse,
    TransactionRead,
)
from app.schemas.intelligence import ActionPlanRead
from app.services.goal_service import _to_goal_read


def _parse_period_month(month_param: str | None) -> tuple[int, int, str]:
    """Parse optional YYYY-MM period or default to current calendar month."""
    if not month_param:
        today = date.today()
        return today.year, today.month, f"{today.year:04d}-{today.month:02d}"

    parts = month_param.strip().split("-")
    if len(parts) != 2:
        raise AppException(
            message="Month parameter must use YYYY-MM format.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="invalid_period_month",
        )
    try:
        year = int(parts[0])
        month = int(parts[1])
        if year < 2000 or year > 2100 or month < 1 or month > 12:
            raise ValueError
    except ValueError as exc:
        raise AppException(
            message="Month parameter must use valid YYYY-MM values.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="invalid_period_month",
        ) from exc

    return year, month, f"{year:04d}-{month:02d}"


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    if month == 12:
        return start, date(year + 1, 1, 1)
    return start, date(year, month + 1, 1)


def _six_month_window(anchor_year: int, anchor_month: int, months: int = 6) -> list[tuple[int, int]]:
    items: list[tuple[int, int]] = []
    y, m = anchor_year, anchor_month
    for _ in range(months):
        items.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    items.reverse()
    return items


def _internal_transfer_subquery(user_id: uuid.UUID):
    return select(GoalContribution.transaction_id).where(
        GoalContribution.user_id == user_id,
        GoalContribution.transaction_id.is_not(None),
    )


async def get_cashflow_history(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    months: int = 6,
    period_month: str | None = None,
) -> list[CashflowPoint]:
    """Compute multi-month cashflow history excluding internal savings transfers."""
    year, month, _ = _parse_period_month(period_month)
    window = _six_month_window(year, month, months=months)
    first_year, first_month = window[0]
    window_start, _ = _month_bounds(first_year, first_month)
    _, window_end = _month_bounds(year, month)

    transfer_subq = _internal_transfer_subquery(user_id)

    yr_col = extract("year", Transaction.occurred_on).label("yr")
    mo_col = extract("month", Transaction.occurred_on).label("mo")

    stmt = (
        select(
            yr_col,
            mo_col,
            Transaction.type,
            func.coalesce(func.sum(Transaction.amount), Decimal("0.00")).label("total"),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.occurred_on >= window_start,
            Transaction.occurred_on < window_end,
            Transaction.id.not_in(transfer_subq),
        )
        .group_by(yr_col, mo_col, Transaction.type)
    )
    rows = (await db.execute(stmt)).all()

    buckets: dict[tuple[int, int], dict[str, Decimal]] = {
        ym: {"income": Decimal("0.00"), "expense": Decimal("0.00")} for ym in window
    }
    for yr_val, mo_val, tx_type, total in rows:
        key = (int(yr_val), int(mo_val))
        if key in buckets:
            buckets[key][tx_type] = Decimal(str(total)).quantize(Decimal("0.01"))

    result: list[CashflowPoint] = []
    for y, m in window:
        inc = buckets[(y, m)]["income"]
        exp = buckets[(y, m)]["expense"]
        result.append(
            CashflowPoint(
                month=f"{y:04d}-{m:02d}",
                month_label=date(y, m, 1).strftime("%b '%y"),
                income=inc,
                expense=exp,
                savings=(inc - exp).quantize(Decimal("0.01")),
            )
        )
    return result


async def get_category_breakdown(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    period_month: str | None = None,
) -> list[CategoryBreakdownItem]:
    """Compute categorized ordinary expenses (excluding internal savings transfers)."""
    year, month, _ = _parse_period_month(period_month)
    start_dt, end_dt = _month_bounds(year, month)
    transfer_subq = _internal_transfer_subquery(user_id)

    stmt = (
        select(
            Transaction.category,
            func.coalesce(func.sum(Transaction.amount), Decimal("0.00")).label("total"),
            func.count(Transaction.id).label("tx_count"),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.type == "expense",
            Transaction.occurred_on >= start_dt,
            Transaction.occurred_on < end_dt,
            Transaction.id.not_in(transfer_subq),
        )
        .group_by(Transaction.category)
        .order_by(func.sum(Transaction.amount).desc())
    )
    rows = (await db.execute(stmt)).all()
    grand_total = sum((Decimal(str(r.total)) for r in rows), Decimal("0.00"))

    items: list[CategoryBreakdownItem] = []
    for row in rows:
        amt = Decimal(str(row.total)).quantize(Decimal("0.01"))
        pct = float(round((amt / grand_total) * Decimal("100"), 1)) if grand_total > Decimal("0") else 0.0
        items.append(
            CategoryBreakdownItem(
                category=row.category,
                amount=amt,
                percentage=pct,
                transaction_count=int(row.tx_count),
            )
        )
    return items


async def get_dashboard_summary(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    period_month: str | None = None,
) -> DashboardSummaryResponse:
    """Compute dynamic KPIs, cashflow, categories, goals, and active plans from PostgreSQL."""
    year, month, period_label = _parse_period_month(period_month)
    start_dt, end_dt = _month_bounds(year, month)
    transfer_subq = _internal_transfer_subquery(user_id)

    account_stats = (
        await db.execute(
            select(
                func.coalesce(func.sum(FinancialAccount.current_balance), Decimal("0.00")),
                func.count(FinancialAccount.id),
            ).where(FinancialAccount.user_id == user_id)
        )
    ).one()
    total_balance = Decimal(str(account_stats[0])).quantize(Decimal("0.01"))
    account_count = int(account_stats[1] or 0)

    monthly_income = Decimal(
        str(
            await db.scalar(
                select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00"))).where(
                    Transaction.user_id == user_id,
                    Transaction.type == "income",
                    Transaction.occurred_on >= start_dt,
                    Transaction.occurred_on < end_dt,
                )
            )
            or Decimal("0.00")
        )
    ).quantize(Decimal("0.01"))

    monthly_expenses = Decimal(
        str(
            await db.scalar(
                select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00"))).where(
                    Transaction.user_id == user_id,
                    Transaction.type == "expense",
                    Transaction.occurred_on >= start_dt,
                    Transaction.occurred_on < end_dt,
                    Transaction.id.not_in(transfer_subq),
                )
            )
            or Decimal("0.00")
        )
    ).quantize(Decimal("0.01"))

    monthly_savings = (monthly_income - monthly_expenses).quantize(Decimal("0.01"))
    if monthly_income > Decimal("0.00") and monthly_savings > Decimal("0.00"):
        savings_rate = min(100, int(round((monthly_savings / monthly_income) * Decimal("100"))))
    else:
        savings_rate = 0

    # Emergency reserve duration based on target month daily burn or trailing 90d fallback
    if monthly_expenses > Decimal("0.00"):
        daily_burn = monthly_expenses / Decimal("30")
        emergency_reserve_days = int(total_balance / daily_burn) if daily_burn > Decimal("0") else 0
    else:
        trailing_start = end_dt - timedelta(days=90)
        trailing_90d = Decimal(
            str(
                await db.scalar(
                    select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00"))).where(
                        Transaction.user_id == user_id,
                        Transaction.type == "expense",
                        Transaction.occurred_on >= trailing_start,
                        Transaction.occurred_on < end_dt,
                        Transaction.id.not_in(transfer_subq),
                    )
                )
                or Decimal("0.00")
            )
        )
        if trailing_90d > Decimal("0.00"):
            daily_burn_90 = trailing_90d / Decimal("90")
            emergency_reserve_days = int(total_balance / daily_burn_90)
        else:
            emergency_reserve_days = 0

    categories = await get_category_breakdown(db, user_id, period_month=period_label)
    cashflow = await get_cashflow_history(db, user_id, months=6, period_month=period_label)

    recent_rows = (
        await db.execute(
            select(Transaction, FinancialAccount.name)
            .join(FinancialAccount, Transaction.account_id == FinancialAccount.id)
            .where(Transaction.user_id == user_id)
            .order_by(Transaction.occurred_on.desc(), Transaction.created_at.desc())
            .limit(5)
        )
    ).all()
    recent_transactions = [
        TransactionRead(
            id=tx.id,
            user_id=tx.user_id,
            account_id=tx.account_id,
            account_name=acc_name,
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
        for tx, acc_name in recent_rows
    ]

    goals = (
        await db.scalars(
            select(SavingsGoal)
            .where(SavingsGoal.user_id == user_id)
            .order_by(SavingsGoal.deadline.asc())
        )
    ).all()
    goal_reads = [_to_goal_read(g) for g in goals]

    plans = (
        await db.scalars(
            select(ActionPlan)
            .options(selectinload(ActionPlan.steps))
            .where(
                ActionPlan.user_id == user_id,
                ActionPlan.status.in_(("active", "in_progress")),
            )
            .order_by(ActionPlan.created_at.desc())
        )
    ).all()
    plan_reads = [ActionPlanRead.model_validate(p) for p in plans]

    anomaly_count = int(
        await db.scalar(
            select(func.count()).select_from(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.is_anomaly.is_(True),
            )
        )
        or 0
    )

    return DashboardSummaryResponse(
        total_balance=total_balance,
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
        monthly_savings=monthly_savings,
        savings_rate=savings_rate,
        emergency_reserve_days=emergency_reserve_days,
        period_month=period_label,
        spending_categories=categories,
        cashflow_history=cashflow,
        recent_transactions=recent_transactions,
        savings_goals=goal_reads,
        active_action_plans=plan_reads,
        anomaly_count=anomaly_count,
        account_count=account_count,
    )
