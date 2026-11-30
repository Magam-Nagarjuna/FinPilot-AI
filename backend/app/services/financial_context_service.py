"""Privacy-preserving financial context builder backed by PostgreSQL and Decimal math."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ml.model_manager import ml_model_manager
from app.schemas.intelligence import DataCard, DataCardDetail
from app.services import (
    account_service,
    alert_service,
    dashboard_service,
    transaction_service,
)

_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_URL_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)
_LONG_DIGITS_PATTERN = re.compile(r"\b\d{4,}\b")
_CONTROL_AND_BRACKETS = re.compile(r"[\x00-\x1f\x7f<>`]")
_INJECTION_PHRASES = re.compile(
    r"(ignore (?:all |previous |above )?instructions|"
    r"system prompt|developer message|you are now|act as|jailbreak|override instructions)",
    re.IGNORECASE,
)
_SENSITIVE_TX_KEYWORDS = re.compile(
    r"\b(otp|pin|cvv|password|secret|aadhaar|pan\s*card|ssn|medical|hospital|diagnosis)\b",
    re.IGNORECASE,
)

TWO_DP = Decimal("0.01")


def _q(value: Decimal | int | float | str) -> Decimal:
    """Quantize a numeric value safely to two decimal places."""
    return Decimal(str(value)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def format_inr(value: Decimal) -> str:
    """Format a Decimal monetary amount cleanly in INR."""
    quantized = _q(value)
    sign = "-" if quantized < 0 else ""
    return f"{sign}INR {abs(quantized):,.2f}"


def sanitize_untrusted_text(value: str | None, *, max_len: int = 48, redact_sensitive: bool = False) -> str:
    """Sanitize user-supplied or ledger strings before including them inside AI prompts."""
    if not value:
        return ""
    cleaned = _CONTROL_AND_BRACKETS.sub(" ", value)
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return ""
    if redact_sensitive and _SENSITIVE_TX_KEYWORDS.search(cleaned):
        return "[Sensitive Entry]"
    cleaned = _EMAIL_PATTERN.sub("[redacted-email]", cleaned)
    cleaned = _URL_PATTERN.sub("[redacted-url]", cleaned)
    cleaned = _LONG_DIGITS_PATTERN.sub("[redacted-id]", cleaned)
    cleaned = _INJECTION_PHRASES.sub("[filtered-phrase]", cleaned)
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


@dataclass(frozen=True)
class FinancialContextSnapshot:
    """Authoritative backend financial metrics and redacted JSON context for Gemini."""

    period_month: str
    total_balance: Decimal
    monthly_income: Decimal
    monthly_expenses: Decimal
    monthly_savings: Decimal
    savings_rate: int
    emergency_reserve_days: int
    daily_burn_rate: Decimal
    emergency_target_90d: Decimal
    emergency_gap_90d: Decimal
    account_count: int
    anomaly_count: int
    unread_alert_count: int
    total_goal_target: Decimal
    total_goal_saved: Decimal
    total_goal_remaining: Decimal
    active_action_plans_count: int
    pending_estimated_savings: Decimal
    spending_categories: list[dict[str, Any]]
    cashflow_history: list[dict[str, Any]]
    goals: list[dict[str, Any]]
    alerts: list[dict[str, Any]]
    action_plans: list[dict[str, Any]]
    recent_transactions: list[dict[str, Any]]
    ml_insights: dict[str, Any]
    context_json: str

    def known_monetary_values(self) -> set[Decimal]:
        """Collect exact Decimal values computed by the backend for verification."""
        values: set[Decimal] = {
            self.total_balance,
            self.monthly_income,
            self.monthly_expenses,
            abs(self.monthly_savings),
            self.daily_burn_rate,
            self.emergency_target_90d,
            self.emergency_gap_90d,
            self.total_goal_target,
            self.total_goal_saved,
            self.total_goal_remaining,
            self.pending_estimated_savings,
        }
        for item in self.spending_categories:
            values.add(_q(item["amount"]))
        for point in self.cashflow_history:
            values.add(_q(point["income"]))
            values.add(_q(point["expense"]))
            values.add(abs(_q(point["savings"])))
        for goal in self.goals:
            values.add(_q(goal["targetAmount"]))
            values.add(_q(goal["currentAmount"]))
            values.add(_q(goal["remainingAmount"]))
            values.add(_q(goal["monthlyContributionTarget"]))
            values.add(_q(goal["requiredMonthlySaving"]))
        for tx in self.recent_transactions:
            values.add(_q(tx["amount"]))
        ml = self.ml_insights or {}
        fc = ml.get("expenseForecast") or {}
        if "nextMonthExpense" in fc:
            values.add(_q(fc["nextMonthExpense"]))
        if "upcomingThreeMonthTotal" in fc:
            values.add(_q(fc["upcomingThreeMonthTotal"]))
        for pt in fc.get("monthlyPoints") or []:
            values.add(_q(pt["predictedExpense"]))
            values.add(_q(pt["potentialSavings"]))
        budgets = ml.get("budgetRecommendations") or {}
        if "totalRecommendedBudget" in budgets:
            values.add(_q(budgets["totalRecommendedBudget"]))
        if "totalEstimatedSavings" in budgets:
            values.add(_q(budgets["totalEstimatedSavings"]))
        for rec in budgets.get("recommendations") or []:
            values.add(_q(rec["recommendedBudget"]))
            values.add(_q(rec["potentialReduction"]))
        for gp in (ml.get("goalProjections") or {}).get("projections") or []:
            values.add(_q(gp["requiredMonthlyContribution"]))
            values.add(_q(gp["expectedShortfall"]))
        return values

    def build_fallback_cards(self) -> list[DataCard]:
        """Generate authoritative backend cards grounded strictly in PostgreSQL calculations."""
        cards: list[DataCard] = [
            DataCard(
                type="income_vs_expenses",
                title=f"Cashflow Overview ({self.period_month})",
                details=[
                    DataCardDetail(label="Total Balance", value=format_inr(self.total_balance)),
                    DataCardDetail(label="Monthly Income", value=format_inr(self.monthly_income)),
                    DataCardDetail(label="Monthly Expenses", value=format_inr(self.monthly_expenses)),
                    DataCardDetail(label="Monthly Net Savings", value=format_inr(self.monthly_savings)),
                    DataCardDetail(label="Savings Rate", value=f"{self.savings_rate}%"),
                ],
            ),
            DataCard(
                type="emergency_reserves",
                title="Emergency Reserve Readiness",
                details=[
                    DataCardDetail(label="Reserve Runway", value=f"{self.emergency_reserve_days} days"),
                    DataCardDetail(label="Est. Daily Burn", value=format_inr(self.daily_burn_rate)),
                    DataCardDetail(label="90-Day Target", value=format_inr(self.emergency_target_90d)),
                    DataCardDetail(label="Remaining Buffer Gap", value=format_inr(self.emergency_gap_90d)),
                ],
            ),
        ]
        if self.spending_categories:
            cards.append(
                DataCard(
                    type="spending_categories",
                    title="Top Spending Categories",
                    details=[
                        DataCardDetail(
                            label=item["category"],
                            value=f"{format_inr(_q(item['amount']))} ({item['percentage']}%)",
                        )
                        for item in self.spending_categories[:4]
                    ],
                )
            )
        if self.goals:
            cards.append(
                DataCard(
                    type="goal_progress",
                    title="Savings Goal Progress",
                    details=[
                        DataCardDetail(
                            label=goal["name"],
                            value=(
                                f"{format_inr(_q(goal['currentAmount']))} / "
                                f"{format_inr(_q(goal['targetAmount']))} ({goal['progressPercent']}%)"
                            ),
                        )
                        for goal in self.goals[:4]
                    ],
                )
            )
        return cards


def _months_until(deadline: date, today: date) -> int:
    if deadline <= today:
        return 1
    diff_months = (deadline.year - today.year) * 12 + (deadline.month - today.month)
    return max(1, diff_months if deadline.day <= today.day else diff_months + 1)


async def build_financial_context(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> FinancialContextSnapshot:
    """Build minimal, privacy-safe financial snapshot for an authenticated user from PostgreSQL."""
    summary = await dashboard_service.get_dashboard_summary(db, user_id)
    accounts = await account_service.list_accounts(db, user_id)
    alerts = await alert_service.list_alerts(db, user_id, unread_only=False)
    tx_page = await transaction_service.list_transactions(db, user_id, limit=25, offset=0)

    today = date.today()
    total_balance = _q(summary.total_balance)
    monthly_income = _q(summary.monthly_income)
    monthly_expenses = _q(summary.monthly_expenses)
    monthly_savings = _q(summary.monthly_savings)
    daily_burn = _q(monthly_expenses / Decimal("30")) if monthly_expenses > 0 else Decimal("0.00")
    emergency_target_90d = _q(monthly_expenses * Decimal("3"))
    emergency_gap_90d = _q(max(Decimal("0.00"), emergency_target_90d - total_balance))

    categories_payload = [
        {
            "category": item.category,
            "amount": str(_q(item.amount)),
            "percentage": item.percentage,
            "transactionCount": item.transaction_count,
        }
        for item in summary.spending_categories[:8]
    ]

    cashflow_payload = [
        {
            "month": point.month,
            "monthLabel": point.month_label,
            "income": str(_q(point.income)),
            "expense": str(_q(point.expense)),
            "savings": str(_q(point.savings)),
        }
        for point in summary.cashflow_history[-6:]
    ]

    goals_payload: list[dict[str, Any]] = []
    total_goal_target = Decimal("0.00")
    total_goal_saved = Decimal("0.00")
    total_goal_remaining = Decimal("0.00")

    for goal in summary.savings_goals[:10]:
        target = _q(goal.target_amount)
        current = _q(goal.current_amount)
        remaining = _q(max(Decimal("0.00"), target - current))
        months_left = _months_until(goal.deadline, today)
        required_monthly = _q(remaining / Decimal(months_left)) if remaining > 0 else Decimal("0.00")

        total_goal_target = _q(total_goal_target + target)
        total_goal_saved = _q(total_goal_saved + current)
        total_goal_remaining = _q(total_goal_remaining + remaining)

        goals_payload.append(
            {
                "name": sanitize_untrusted_text(goal.name, max_len=48) or "Savings Goal",
                "category": sanitize_untrusted_text(goal.category, max_len=32),
                "currentAmount": str(current),
                "targetAmount": str(target),
                "remainingAmount": str(remaining),
                "progressPercent": goal.progress_percent,
                "deadline": goal.deadline.isoformat(),
                "monthsRemaining": months_left,
                "monthlyContributionTarget": str(_q(goal.monthly_contribution_target)),
                "requiredMonthlySaving": str(required_monthly),
            }
        )

    alerts_payload = [
        {
            "type": alert.type,
            "title": sanitize_untrusted_text(alert.title, max_len=64),
            "message": sanitize_untrusted_text(alert.message, max_len=140),
            "isRead": alert.is_read,
        }
        for alert in alerts[:8]
    ]
    unread_alert_count = sum(1 for alert in alerts if not alert.is_read)

    action_plans_payload: list[dict[str, Any]] = []
    pending_estimated_savings = Decimal("0.00")
    for plan in summary.active_action_plans[:5]:
        pending_steps = [step for step in plan.steps if step.status in ("pending", "approved")]
        plan_pending_est = _q(sum((step.estimated_saving for step in pending_steps), Decimal("0.00")))
        pending_estimated_savings = _q(pending_estimated_savings + plan_pending_est)
        action_plans_payload.append(
            {
                "goalTitle": sanitize_untrusted_text(plan.goal_title, max_len=64),
                "status": plan.status,
                "timeframe": sanitize_untrusted_text(plan.timeframe, max_len=32),
                "estimatedTargetSavingsOnly": str(_q(plan.target_savings)),
                "pendingStepsCount": len(pending_steps),
                "pendingEstimatedSavingsOnly": str(plan_pending_est),
            }
        )

    # Sort anomalous transactions first, then most recent, capped at 15 minimal records.
    ordered_txs = sorted(
        tx_page.items,
        key=lambda item: (not item.is_anomaly, -item.occurred_on.toordinal()),
    )[:15]
    recent_tx_payload = [
        {
            "occurredOn": tx.occurred_on.isoformat(),
            "category": tx.category,
            "type": tx.type,
            "amount": str(_q(tx.amount)),
            "status": tx.status,
            "isAnomaly": tx.is_anomaly,
            "label": sanitize_untrusted_text(tx.title, max_len=32, redact_sensitive=True) or tx.category,
        }
        for tx in ordered_txs
    ]

    accounts_payload = [
        {
            "accountRef": f"Account {index + 1}",
            "accountType": acc.account_type,
            "currency": acc.currency,
            "balance": str(_q(acc.current_balance)),
        }
        for index, acc in enumerate(accounts)
    ]

    discretionary_categories = [
        item
        for item in categories_payload
        if item["category"] in {"Food & Dining", "Shopping", "Entertainment", "Transport"}
    ][:3]

    # Compute privacy-preserving Phase 10 ML insights without syncing alerts or sending raw IDs.
    ml_overview = await ml_model_manager.get_overview(db, user_id, sync_alerts=False)
    ml_insights_payload = {
        "anomalyDetection": {
            "method": ml_overview.anomalies.detection_method,
            "sufficientData": ml_overview.anomalies.sufficient_data,
            "minimumTransactionsRequired": ml_overview.anomalies.minimum_transactions_required,
            "analyzedCount": ml_overview.anomalies.analyzed_transaction_count,
            "flaggedItems": [
                {
                    "category": item.category,
                    "amount": str(_q(item.amount)),
                    "occurredOn": item.occurred_on.isoformat(),
                    "severity": item.severity,
                    "score": item.anomaly_score,
                    "method": item.detection_method,
                    "explanation": sanitize_untrusted_text(item.explanation, max_len=96),
                }
                for item in ml_overview.anomalies.anomalies[:5]
            ],
        },
        "expenseForecast": {
            "method": ml_overview.expense_forecast.method,
            "sufficientData": ml_overview.expense_forecast.sufficient_data,
            "minimumMonthsRequired": ml_overview.expense_forecast.minimum_months_required,
            "historyMonthsAvailable": ml_overview.expense_forecast.history_months_available,
            "nextMonthExpense": str(_q(ml_overview.expense_forecast.next_month_expense)),
            "upcomingThreeMonthTotal": str(_q(ml_overview.expense_forecast.upcoming_three_month_total)),
            "monthlyPoints": [
                {
                    "month": pt.month,
                    "predictedExpense": str(_q(pt.predicted_expense)),
                    "predictedCashflow": str(_q(pt.predicted_cashflow)),
                    "potentialSavings": str(_q(pt.potential_savings)),
                }
                for pt in ml_overview.expense_forecast.monthly_points[:3]
            ],
        },
        "recurringExpenses": {
            "estimatedMonthlyCommitments": str(_q(ml_overview.recurring_expenses.estimated_monthly_commitments)),
            "items": [
                {
                    "category": item.category,
                    "amount": str(_q(item.recurring_amount)),
                    "frequency": item.frequency,
                    "nextPaymentDate": item.estimated_next_payment_date.isoformat(),
                    "confidence": item.confidence,
                }
                for item in ml_overview.recurring_expenses.items[:5]
            ],
        },
        "budgetRecommendations": {
            "totalRecommendedBudget": str(_q(ml_overview.budget_recommendations.total_recommended_budget)),
            "totalEstimatedSavings": str(_q(ml_overview.budget_recommendations.total_estimated_savings)),
            "recommendations": [
                {
                    "category": r.category,
                    "recommendedBudget": str(_q(r.recommended_budget)),
                    "potentialReduction": str(_q(r.potential_reduction)),
                    "utilizationPercent": r.utilization_percent,
                }
                for r in ml_overview.budget_recommendations.recommendations[:6]
            ],
        },
        "goalProjections": {
            "projections": [
                {
                    "goalName": sanitize_untrusted_text(p.goal_name, max_len=48),
                    "requiredMonthlyContribution": str(_q(p.required_monthly_contribution)),
                    "expectedShortfall": str(_q(p.expected_shortfall)),
                    "estimatedCompletionDate": p.estimated_completion_date.isoformat() if p.estimated_completion_date else None,
                    "onTrack": p.on_track,
                }
                for p in ml_overview.goal_projections.projections[:6]
            ],
        },
        "financialHealth": {
            "overallScore": ml_overview.financial_health.overall_score,
            "statusLabel": ml_overview.financial_health.status_label,
            "notAnOfficialCreditScore": True,
        },
    }

    structured_context = {
        "currency": "INR",
        "periodMonth": summary.period_month,
        "authoritativeMetrics": {
            "totalAvailableBalance": str(total_balance),
            "monthlyIncome": str(monthly_income),
            "monthlyExpenses": str(monthly_expenses),
            "monthlySavings": str(monthly_savings),
            "savingsRatePercent": summary.savings_rate,
            "emergencyReserveDays": summary.emergency_reserve_days,
            "estimatedDailyBurn": str(daily_burn),
            "emergency90DayTarget": str(emergency_target_90d),
            "emergency90DayGap": str(emergency_gap_90d),
            "accountCount": summary.account_count,
            "anomalyCount": summary.anomaly_count,
            "unreadAlertCount": unread_alert_count,
            "totalGoalTarget": str(total_goal_target),
            "totalGoalSaved": str(total_goal_saved),
            "totalGoalRemaining": str(total_goal_remaining),
            "activeActionPlansEstimatedSavingsOnly": str(pending_estimated_savings),
        },
        "accountsSummary": accounts_payload,
        "spendingCategoryBreakdown": categories_payload,
        "topDiscretionaryCategories": discretionary_categories,
        "sixMonthCashflow": cashflow_payload,
        "savingsGoals": goals_payload,
        "alerts": alerts_payload,
        "existingActionPlans": action_plans_payload,
        "recentTransactionsRedacted": recent_tx_payload,
        "mlInsights": ml_insights_payload,
    }

    context_json = json.dumps(structured_context, ensure_ascii=True, separators=(",", ":"))

    return FinancialContextSnapshot(
        period_month=summary.period_month,
        total_balance=total_balance,
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
        monthly_savings=monthly_savings,
        savings_rate=summary.savings_rate,
        emergency_reserve_days=summary.emergency_reserve_days,
        daily_burn_rate=daily_burn,
        emergency_target_90d=emergency_target_90d,
        emergency_gap_90d=emergency_gap_90d,
        account_count=summary.account_count,
        anomaly_count=summary.anomaly_count,
        unread_alert_count=unread_alert_count,
        total_goal_target=total_goal_target,
        total_goal_saved=total_goal_saved,
        total_goal_remaining=total_goal_remaining,
        active_action_plans_count=len(action_plans_payload),
        pending_estimated_savings=pending_estimated_savings,
        spending_categories=categories_payload,
        cashflow_history=cashflow_payload,
        goals=goals_payload,
        alerts=alerts_payload,
        action_plans=action_plans_payload,
        recent_transactions=recent_tx_payload,
        ml_insights=ml_insights_payload,
        context_json=context_json,
    )
