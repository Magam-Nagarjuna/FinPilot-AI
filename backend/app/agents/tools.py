"""Allowlisted, user-scoped PostgreSQL financial tools using Decimal calculations."""

from __future__ import annotations

import uuid
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Awaitable, Callable

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.ml.model_manager import ml_model_manager
from app.services import (
    account_service,
    alert_service,
    dashboard_service,
    goal_service,
    transaction_service,
)

TWO_DP = Decimal("0.01")

DISCRETIONARY_REDUCTION_CAPS: dict[str, Decimal] = {
    "Food & Dining": Decimal("0.25"),
    "Shopping": Decimal("0.30"),
    "Entertainment": Decimal("0.35"),
    "Transport": Decimal("0.15"),
    "Utilities": Decimal("0.10"),
}


def _q(value: Decimal | int | float | str) -> Decimal:
    return Decimal(str(value)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


async def get_financial_summary(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Retrieve authoritative balance, monthly cashflow, savings rate, and account count."""
    summary = await dashboard_service.get_dashboard_summary(db, user_id)
    accounts = await account_service.list_accounts(db, user_id)
    return {
        "periodMonth": summary.period_month,
        "totalBalance": str(_q(summary.total_balance)),
        "monthlyIncome": str(_q(summary.monthly_income)),
        "monthlyExpenses": str(_q(summary.monthly_expenses)),
        "monthlySavings": str(_q(summary.monthly_savings)),
        "savingsRate": summary.savings_rate,
        "emergencyReserveDays": summary.emergency_reserve_days,
        "accountCount": summary.account_count,
        "anomalyCount": summary.anomaly_count,
        "accounts": [
            {
                "accountRef": f"Account {idx + 1}",
                "accountType": acc.account_type,
                "currency": acc.currency,
                "currentBalance": str(_q(acc.current_balance)),
            }
            for idx, acc in enumerate(accounts)
        ],
    }


async def analyze_spending_categories(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Break down ordinary spending across categories with exact Decimal totals."""
    items = await dashboard_service.get_category_breakdown(db, user_id)
    total = _q(sum((item.amount for item in items), Decimal("0.00")))
    return {
        "totalCategorizedSpending": str(total),
        "categories": [
            {
                "category": item.category,
                "amount": str(_q(item.amount)),
                "percentage": item.percentage,
                "transactionCount": item.transaction_count,
            }
            for item in items
        ],
    }


async def analyze_cashflow(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Retrieve 6-month income vs expense cashflow trend."""
    points = await dashboard_service.get_cashflow_history(db, user_id, months=6)
    avg_income = (
        _q(sum((p.income for p in points), Decimal("0.00")) / Decimal(len(points)))
        if points
        else Decimal("0.00")
    )
    avg_expense = (
        _q(sum((p.expense for p in points), Decimal("0.00")) / Decimal(len(points)))
        if points
        else Decimal("0.00")
    )
    return {
        "averageMonthlyIncome": str(avg_income),
        "averageMonthlyExpense": str(avg_expense),
        "averageMonthlyNet": str(_q(avg_income - avg_expense)),
        "points": [
            {
                "month": p.month,
                "monthLabel": p.month_label,
                "income": str(_q(p.income)),
                "expense": str(_q(p.expense)),
                "savings": str(_q(p.savings)),
            }
            for p in points
        ],
    }


async def identify_unusual_transactions(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """List flagged/anomalous transactions and potential recurring high-value charges."""
    anomalies = await transaction_service.list_transactions(
        db, user_id, is_anomaly=True, limit=15, offset=0
    )
    recent = await transaction_service.list_transactions(db, user_id, limit=25, offset=0)
    return {
        "anomalyCount": anomalies.total,
        "anomalies": [
            {
                "occurredOn": tx.occurred_on.isoformat(),
                "category": tx.category,
                "amount": str(_q(tx.amount)),
                "type": tx.type,
                "status": tx.status,
                "reason": tx.anomaly_reason or "Flagged spending outlier",
            }
            for tx in anomalies.items
        ],
        "recentExpenseCount": sum(1 for tx in recent.items if tx.type == "expense"),
    }


async def evaluate_savings_goals(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Evaluate active savings goals, shortfalls, and progress percentages."""
    goals = await goal_service.list_goals(db, user_id)
    goal_items: list[dict[str, Any]] = []
    total_target = Decimal("0.00")
    total_saved = Decimal("0.00")
    total_monthly_target = Decimal("0.00")
    for goal in goals:
        target = _q(goal.target_amount)
        current = _q(goal.current_amount)
        remaining = _q(max(Decimal("0.00"), target - current))
        total_target = _q(total_target + target)
        total_saved = _q(total_saved + current)
        total_monthly_target = _q(total_monthly_target + goal.monthly_contribution_target)
        goal_items.append(
            {
                "name": goal.name[:48],
                "category": goal.category,
                "currentAmount": str(current),
                "targetAmount": str(target),
                "remainingAmount": str(remaining),
                "progressPercent": goal.progress_percent,
                "deadline": goal.deadline.isoformat(),
                "monthlyContributionTarget": str(_q(goal.monthly_contribution_target)),
            }
        )
    return {
        "goalCount": len(goal_items),
        "totalGoalTarget": str(total_target),
        "totalGoalSaved": str(total_saved),
        "totalGoalRemaining": str(_q(max(Decimal("0.00"), total_target - total_saved))),
        "combinedMonthlyTarget": str(total_monthly_target),
        "goals": goal_items,
    }


async def calculate_emergency_reserve(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Calculate emergency reserve coverage in days and target 90-day buffer gap."""
    summary = await dashboard_service.get_dashboard_summary(db, user_id)
    monthly_expenses = _q(summary.monthly_expenses)
    total_balance = _q(summary.total_balance)
    daily_burn = _q(monthly_expenses / Decimal("30")) if monthly_expenses > 0 else Decimal("0.00")
    target_90d = _q(monthly_expenses * Decimal("3"))
    gap_90d = _q(max(Decimal("0.00"), target_90d - total_balance))
    return {
        "totalBalance": str(total_balance),
        "monthlyExpenses": str(monthly_expenses),
        "dailyBurnRate": str(daily_burn),
        "emergencyReserveDays": summary.emergency_reserve_days,
        "target90DayReserve": str(target_90d),
        "reserveGap90Day": str(gap_90d),
    }


async def identify_savings_opportunities(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Compute conservative, non-overlapping monthly savings headroom per spending category."""
    categories = await dashboard_service.get_category_breakdown(db, user_id)
    summary = await dashboard_service.get_dashboard_summary(db, user_id)

    opportunities: list[dict[str, Any]] = []
    total_reducible = Decimal("0.00")
    for item in categories:
        ratio = DISCRETIONARY_REDUCTION_CAPS.get(item.category)
        if ratio is None or item.amount <= Decimal("0.00"):
            continue
        suggested_cap_saving = _q(item.amount * ratio)
        if suggested_cap_saving <= Decimal("0.00"):
            continue
        total_reducible = _q(total_reducible + suggested_cap_saving)
        opportunities.append(
            {
                "category": item.category,
                "currentMonthlySpend": str(_q(item.amount)),
                "maxRecommendedMonthlyReduction": str(suggested_cap_saving),
                "reductionPercentCap": int((ratio * Decimal("100")).to_integral_value()),
            }
        )

    surplus_capacity = _q(max(Decimal("0.00"), summary.monthly_savings))
    combined_safe_capacity = _q(total_reducible + surplus_capacity)
    return {
        "opportunities": opportunities,
        "totalDiscretionarySavingsHeadroom": str(total_reducible),
        "currentMonthlySurplus": str(surplus_capacity),
        "combinedSafeMonthlyCapacity": str(combined_safe_capacity),
    }


async def calculate_budget_recommendations(
    db: AsyncSession,
    user_id: uuid.UUID,
    target_monthly_saving: Decimal | None = None,
) -> dict[str, Any]:
    """Compute 50/30/20-style budget targets bounded by actual user income and expenses."""
    summary = await dashboard_service.get_dashboard_summary(db, user_id)
    income = _q(summary.monthly_income)
    expenses = _q(summary.monthly_expenses)
    opps = await identify_savings_opportunities(db, user_id)

    recommended_savings = _q(income * Decimal("0.20")) if income > 0 else Decimal("0.00")
    safe_cap = Decimal(opps["combinedSafeMonthlyCapacity"])
    if target_monthly_saving is not None and target_monthly_saving > 0:
        realistic_target = _q(min(target_monthly_saving, max(safe_cap, recommended_savings)))
    else:
        realistic_target = _q(min(recommended_savings, safe_cap)) if safe_cap > 0 else recommended_savings

    return {
        "monthlyIncome": str(income),
        "monthlyExpenses": str(expenses),
        "recommended20PercentSavings": str(recommended_savings),
        "safeMonthlySavingsCap": str(safe_cap),
        "realisticMonthlyTarget": str(realistic_target),
    }


async def retrieve_financial_alerts(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Fetch user-owned financial alerts."""
    alerts = await alert_service.list_alerts(db, user_id, unread_only=False)
    return {
        "unreadCount": sum(1 for a in alerts if not a.is_read),
        "alerts": [
            {
                "type": a.type,
                "title": a.title[:64],
                "message": a.message[:140],
                "isRead": a.is_read,
            }
            for a in alerts[:8]
        ],
    }


async def get_expense_forecast(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Return read-only ML/baseline expense forecast for the authenticated user."""
    overview = await ml_model_manager.get_overview(db, user_id, sync_alerts=False)
    return overview.expense_forecast.model_dump(by_alias=True, mode="json")


async def get_anomaly_predictions(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Return read-only Isolation Forest or rule-based spending anomaly insights."""
    overview = await ml_model_manager.get_overview(db, user_id, sync_alerts=False)
    return overview.anomalies.model_dump(by_alias=True, mode="json")


async def get_recurring_expenses(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Return detected recurring subscriptions and bill cadences."""
    overview = await ml_model_manager.get_overview(db, user_id, sync_alerts=False)
    return overview.recurring_expenses.model_dump(by_alias=True, mode="json")


async def get_budget_recommendations(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Return grounded per-category budget recommendations without double counting."""
    overview = await ml_model_manager.get_overview(db, user_id, sync_alerts=False)
    return overview.budget_recommendations.model_dump(by_alias=True, mode="json")


async def get_goal_projections(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Return completion timelines and shortfalls for savings goals."""
    overview = await ml_model_manager.get_overview(db, user_id, sync_alerts=False)
    return overview.goal_projections.model_dump(by_alias=True, mode="json")


async def get_financial_health_score(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Return explainable 0-100 financial wellness score and factor weights."""
    overview = await ml_model_manager.get_overview(db, user_id, sync_alerts=False)
    return overview.financial_health.model_dump(by_alias=True, mode="json")


ToolFn = Callable[[AsyncSession, uuid.UUID], Awaitable[dict[str, Any]]]

ALLOWED_AGENT_TOOLS: dict[str, ToolFn] = {
    "get_financial_summary": get_financial_summary,
    "analyze_spending_categories": analyze_spending_categories,
    "analyze_cashflow": analyze_cashflow,
    "identify_unusual_transactions": identify_unusual_transactions,
    "evaluate_savings_goals": evaluate_savings_goals,
    "calculate_emergency_reserve": calculate_emergency_reserve,
    "identify_savings_opportunities": identify_savings_opportunities,
    "calculate_budget_recommendations": calculate_budget_recommendations,
    "retrieve_financial_alerts": retrieve_financial_alerts,
    "get_expense_forecast": get_expense_forecast,
    "get_anomaly_predictions": get_anomaly_predictions,
    "get_recurring_expenses": get_recurring_expenses,
    "get_budget_recommendations": get_budget_recommendations,
    "get_goal_projections": get_goal_projections,
    "get_financial_health_score": get_financial_health_score,
}


async def run_allowlisted_tool(
    tool_name: str,
    db: AsyncSession,
    user_id: uuid.UUID,
) -> dict[str, Any]:
    """Execute only explicitly allowlisted user-scoped financial tools."""
    fn = ALLOWED_AGENT_TOOLS.get(tool_name)
    if fn is None:
        raise AppException(
            message=f"Tool '{tool_name}' is not permitted for Financial Action Agent.",
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="tool_not_allowed",
        )
    return await fn(db, user_id)
