"""Savings goal projections and explainable 0-100 Financial Health Score."""

from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import Decimal

from app.ml.preprocessing import PreprocessedUserDataset, q_money
from app.schemas.analytics import (
    BudgetRecommendationsResponse,
    ExpenseForecastResponse,
    FinancialHealthResponse,
    GoalProjectionItem,
    GoalProjectionsResponse,
    GoalScenario,
    HealthScoreFactor,
)


def _months_between(start_date: date, end_date: date) -> int:
    if end_date <= start_date:
        return 1
    months = (end_date.year - start_date.year) * 12 + (end_date.month - start_date.month)
    return max(1, months if end_date.day <= start_date.day else months + 1)


def project_savings_goals(
    dataset: PreprocessedUserDataset,
    *,
    forecast: ExpenseForecastResponse,
    today: date | None = None,
) -> GoalProjectionsResponse:
    """Compute goal completion timelines, shortfalls, and alternative contribution scenarios."""
    ref_today = today or date.today()
    available_monthly_savings = Decimal("0.00")
    if forecast.monthly_points:
        available_monthly_savings = max(
            Decimal("0.00"), forecast.monthly_points[0].potential_savings
        )
    elif dataset.latest_month_income > dataset.latest_month_expenses:
        available_monthly_savings = q_money(
            dataset.latest_month_income - dataset.latest_month_expenses
        )

    if not dataset.goals:
        return GoalProjectionsResponse(
            available_monthly_savings=available_monthly_savings,
            projections=[],
            disclaimer=(
                "No active savings goals configured yet. Create a savings goal to view completion "
                "projections and contribution scenarios."
            ),
        )

    projections: list[GoalProjectionItem] = []
    for goal in dataset.goals:
        target = q_money(goal["target_amount"])
        current = q_money(goal["current_amount"])
        remaining = q_money(max(Decimal("0.00"), target - current))
        deadline: date = goal["deadline"]
        months_left = _months_between(ref_today, deadline)

        required_monthly = (
            q_money(remaining / Decimal(months_left)) if remaining > Decimal("0.00") else Decimal("0.00")
        )
        configured_monthly = q_money(goal.get("monthly_contribution_target") or "0.00")

        # Estimate historical pace from recorded GoalContributions for this goal.
        goal_contribs = [
            c for c in dataset.contributions if str(c["goal_id"]) == str(goal["id"])
        ]
        if goal_contribs:
            contrib_sum = sum((q_money(c["amount"]) for c in goal_contribs), Decimal("0.00"))
            distinct_months = max(1, len({c["contributed_at"].strftime("%Y-%m") for c in goal_contribs}))
            observed_monthly = q_money(contrib_sum / Decimal(distinct_months))
            pace_monthly = max(configured_monthly, observed_monthly)
        else:
            pace_monthly = configured_monthly

        projected_by_deadline = q_money(pace_monthly * Decimal(months_left))
        shortfall = q_money(max(Decimal("0.00"), remaining - projected_by_deadline))
        on_track = remaining == Decimal("0.00") or pace_monthly >= required_monthly

        est_completion: date | None = None
        if remaining == Decimal("0.00"):
            est_completion = ref_today
        elif pace_monthly > Decimal("0.00"):
            months_needed = int(math.ceil(float(remaining / pace_monthly)))
            months_needed = min(240, max(1, months_needed))
            est_completion = ref_today + timedelta(days=months_needed * 30)

        scenarios: list[GoalScenario] = []
        for label, rate in [
            ("Current Pace", pace_monthly),
            ("On-Time Target", required_monthly),
            ("Accelerated (+20%)", q_money(max(required_monthly, pace_monthly) * Decimal("1.20"))),
        ]:
            if remaining == Decimal("0.00"):
                scenarios.append(
                    GoalScenario(
                        name=label,
                        monthly_contribution=Decimal("0.00"),
                        estimated_completion_date=ref_today,
                        months_to_complete=0,
                    )
                )
            elif rate > Decimal("0.00"):
                m_req = min(240, max(1, int(math.ceil(float(remaining / rate)))))
                scenarios.append(
                    GoalScenario(
                        name=label,
                        monthly_contribution=rate,
                        estimated_completion_date=ref_today + timedelta(days=m_req * 30),
                        months_to_complete=m_req,
                    )
                )
            else:
                scenarios.append(
                    GoalScenario(
                        name=label,
                        monthly_contribution=Decimal("0.00"),
                        estimated_completion_date=None,
                        months_to_complete=None,
                    )
                )

        note = (
            "Goal already funded."
            if remaining == Decimal("0.00")
            else (
                f"On track at ₹{pace_monthly:,.2f}/mo."
                if on_track
                else f"Needs +₹{q_money(max(Decimal('0.00'), required_monthly - pace_monthly)):,.2f}/mo to meet {deadline.isoformat()}."
            )
        )

        projections.append(
            GoalProjectionItem(
                goal_id=goal["id"],
                goal_name=str(goal["name"]),
                current_amount=current,
                target_amount=target,
                remaining_amount=remaining,
                deadline=deadline,
                required_monthly_contribution=required_monthly,
                current_monthly_contribution=pace_monthly,
                expected_shortfall=shortfall,
                estimated_completion_date=est_completion,
                on_track=on_track,
                scenarios=scenarios,
                projection_note=note,
            )
        )

    return GoalProjectionsResponse(
        available_monthly_savings=available_monthly_savings,
        projections=projections,
        disclaimer=(
            "Goal projections are non-binding planning estimates derived from current balances, "
            "deadlines, and contribution targets; actual outcomes depend on future deposits."
        ),
    )


def compute_financial_health_score(
    dataset: PreprocessedUserDataset,
    *,
    budgets: BudgetRecommendationsResponse,
    goals_proj: GoalProjectionsResponse,
) -> FinancialHealthResponse:
    """Compute explainable 0-100 Financial Wellness Score (never a credit score)."""
    income = dataset.latest_month_income
    expenses = dataset.latest_month_expenses
    balance = dataset.total_balance

    if len(dataset.accounts) == 0 and len(dataset.ordinary_records) == 0 and len(dataset.goals) == 0:
        return FinancialHealthResponse(
            overall_score=0,
            status_label="Insufficient Data",
            factors=[
                HealthScoreFactor(
                    key="savings_rate",
                    name="Savings Rate",
                    weight_percent=30,
                    score=0.0,
                    weighted_contribution=0.0,
                    available=False,
                    explanation="No monthly income/expense history recorded yet.",
                ),
                HealthScoreFactor(
                    key="emergency_reserve",
                    name="Emergency Reserve",
                    weight_percent=25,
                    score=0.0,
                    weighted_contribution=0.0,
                    available=False,
                    explanation="No account balances or monthly burn data recorded yet.",
                ),
                HealthScoreFactor(
                    key="income_expense_balance",
                    name="Income-Expense Balance",
                    weight_percent=20,
                    score=0.0,
                    weighted_contribution=0.0,
                    available=False,
                    explanation="No cashflow data recorded yet.",
                ),
                HealthScoreFactor(
                    key="budget_adherence",
                    name="Budget Adherence",
                    weight_percent=15,
                    score=0.0,
                    weighted_contribution=0.0,
                    available=False,
                    explanation="No categorized spending data recorded yet.",
                ),
                HealthScoreFactor(
                    key="goal_progress",
                    name="Savings Goal Progress",
                    weight_percent=10,
                    score=0.0,
                    weighted_contribution=0.0,
                    available=False,
                    explanation="No savings goals created yet.",
                ),
            ],
            disclaimer=(
                "FinPilot Wellness Score reflects personal cashflow habits only and is NOT an "
                "official credit score, bureau score, or lending eligibility assessment."
            ),
        )

    factors: list[HealthScoreFactor] = []

    # 1. Savings Rate (30%) -> 30%+ savings rate scores 100
    if income > Decimal("0.00"):
        sr = max(0.0, float((income - expenses) / income * Decimal("100")))
        sr_score = min(100.0, round(sr / 30.0 * 100.0, 1))
        sr_avail = True
        sr_exp = f"Current monthly savings rate is {sr:.1f}% (target benchmark >= 30%)."
    else:
        sr_score = 0.0
        sr_avail = False
        sr_exp = "Monthly income not recorded yet for savings rate calculation."
    factors.append(
        HealthScoreFactor(
            key="savings_rate",
            name="Savings Rate",
            weight_percent=30,
            score=sr_score,
            weighted_contribution=round(sr_score * 0.30, 2),
            available=sr_avail,
            explanation=sr_exp,
        )
    )

    # 2. Emergency Reserve (25%) -> 180 days (6 months) scores 100
    if expenses > Decimal("0.00"):
        daily_burn = expenses / Decimal("30")
        days_cov = float(balance / daily_burn) if daily_burn > Decimal("0.00") else 0.0
        er_score = min(100.0, round(days_cov / 180.0 * 100.0, 1))
        er_avail = True
        er_exp = f"Liquid balance covers ~{int(round(days_cov))} days of expenses (target 180 days)."
    elif balance > Decimal("0.00"):
        er_score = 75.0
        er_avail = True
        er_exp = f"Liquid reserve of ₹{balance:,.2f} recorded with zero monthly expenses."
    else:
        er_score = 0.0
        er_avail = False
        er_exp = "No balance or expense data available to measure emergency runway."
    factors.append(
        HealthScoreFactor(
            key="emergency_reserve",
            name="Emergency Reserve",
            weight_percent=25,
            score=er_score,
            weighted_contribution=round(er_score * 0.25, 2),
            available=er_avail,
            explanation=er_exp,
        )
    )

    # 3. Income-Expense Balance (20%)
    if income > Decimal("0.00"):
        ratio = float(expenses / income)
        if ratio <= 0.50:
            ieb_score = 100.0
        elif ratio <= 1.00:
            ieb_score = max(10.0, round((1.10 - ratio) / 0.60 * 100.0, 1))
        else:
            ieb_score = 0.0
        ieb_avail = True
        ieb_exp = f"Expenses represent {ratio * 100:.1f}% of monthly income."
    else:
        ieb_score = 0.0
        ieb_avail = False
        ieb_exp = "Monthly income unavailable for income-to-expense ratio."
    factors.append(
        HealthScoreFactor(
            key="income_expense_balance",
            name="Income-Expense Balance",
            weight_percent=20,
            score=ieb_score,
            weighted_contribution=round(ieb_score * 0.20, 2),
            available=ieb_avail,
            explanation=ieb_exp,
        )
    )

    # 4. Budget Adherence (15%)
    if budgets.recommendations:
        over_items = [r for r in budgets.recommendations if r.utilization_percent > 100.0]
        adherence_ratio = 1.0 - (len(over_items) / len(budgets.recommendations))
        ba_score = round(max(0.0, adherence_ratio * 100.0), 1)
        ba_avail = True
        ba_exp = (
            f"{len(budgets.recommendations) - len(over_items)} of {len(budgets.recommendations)} "
            "categories are within recommended budget ceilings."
        )
    else:
        ba_score = 0.0
        ba_avail = False
        ba_exp = "Not enough expense history to benchmark category adherence."
    factors.append(
        HealthScoreFactor(
            key="budget_adherence",
            name="Budget Adherence",
            weight_percent=15,
            score=ba_score,
            weighted_contribution=round(ba_score * 0.15, 2),
            available=ba_avail,
            explanation=ba_exp,
        )
    )

    # 5. Savings Goal Progress (10%)
    if goals_proj.projections:
        pcts = [
            min(100.0, float(p.current_amount / p.target_amount * Decimal("100")))
            for p in goals_proj.projections
            if p.target_amount > Decimal("0.00")
        ]
        gp_score = round(sum(pcts) / len(pcts), 1) if pcts else 0.0
        gp_avail = True
        on_track_cnt = sum(1 for p in goals_proj.projections if p.on_track)
        gp_exp = f"Average funding progress is {gp_score:.1f}% across {len(goals_proj.projections)} goal(s) ({on_track_cnt} on track)."
    else:
        gp_score = 0.0
        gp_avail = False
        gp_exp = "No active savings goals configured yet."
    factors.append(
        HealthScoreFactor(
            key="goal_progress",
            name="Savings Goal Progress",
            weight_percent=10,
            score=gp_score,
            weighted_contribution=round(gp_score * 0.10, 2),
            available=gp_avail,
            explanation=gp_exp,
        )
    )

    # Normalize score across available weights so missing optional factors don't unfairly break score,
    # while keeping raw weighted contributions transparent.
    avail_weight = sum(f.weight_percent for f in factors if f.available)
    raw_total = sum(f.weighted_contribution for f in factors)
    overall = int(round((raw_total / avail_weight) * 100.0)) if avail_weight > 0 else 0
    overall = max(0, min(100, overall))

    if overall >= 80:
        status_label = "Strong"
    elif overall >= 65:
        status_label = "Healthy"
    elif overall >= 45:
        status_label = "Fair"
    else:
        status_label = "Needs Attention"

    return FinancialHealthResponse(
        overall_score=overall,
        status_label=status_label,  # type: ignore[arg-type]
        factors=factors,
        disclaimer=(
            "FinPilot Wellness Score is an educational cashflow indicator only and is NOT an "
            "official credit score, CIBIL score, or lending eligibility assessment."
        ),
    )
