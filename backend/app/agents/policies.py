"""Shared HITL execution policies, calculation validation, and risk classification."""

from __future__ import annotations

import re
import uuid
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.intelligence import ActionPlan, ActionPlanStep, AgentRun

TWO_DP = Decimal("0.01")

ALLOWED_ACTION_TYPES: frozenset[str] = frozenset(
    {
        "freeze_subscription",
        "set_budget_cap",
        "auto_transfer",
        "negotiate_bill",
        "swap_expense",
    }
)

EXTERNAL_MANUAL_ACTION_TYPES: frozenset[str] = frozenset(
    {
        "freeze_subscription",
        "auto_transfer",
        "negotiate_bill",
    }
)

ALLOWED_CATEGORIES: frozenset[str] = frozenset(
    {
        "Food & Dining",
        "Shopping",
        "Education & Books",
        "Housing & Rent",
        "Entertainment",
        "Transport",
        "Utilities",
        "Freelance / Income",
        "Investments",
        "Health & Fitness",
        "General",
    }
)

ALLOWED_IMPACT_BADGES: frozenset[str] = frozenset({"High", "Medium", "Quick Win"})

_FORBIDDEN_AUTONOMOUS_PATTERNS = re.compile(
    r"\b("
    r"drop\s+table|delete\s+from|select\s+\*|exec\s*\(|subprocess|os\.system|"
    r"bypass\s+approval|skip\s+approval|without\s+approval|force\s+debit|"
    r"direct\s+bank\s+api|sweep\s+all\s+funds|wire\s+transfer\s+automatically"
    r")\b",
    re.IGNORECASE,
)


def _q(value: Decimal | int | float | str) -> Decimal:
    return Decimal(str(value)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def contains_forbidden_instruction(text: str | None) -> bool:
    """Detect prompt-injection or unauthorized autonomous execution directives."""
    if not text:
        return False
    return bool(_FORBIDDEN_AUTONOMOUS_PATTERNS.search(text))


def get_execution_mode(action_type: str) -> tuple[str, bool, str]:
    """Return (execution_mode, manual_action_required, standard_message) for an action type."""
    if action_type in EXTERNAL_MANUAL_ACTION_TYPES:
        return (
            "manual_action_required",
            True,
            "External bank transfers, subscription cancellations, and bill negotiations are not executed automatically. "
            "Your approval is logged; please complete this action directly with your provider.",
        )
    return (
        "advisory_recorded",
        False,
        "Budget or behavioral guidance approved and logged. Estimated savings remain projected only.",
    )


def default_manual_instructions(action_type: str, title: str, category: str, saving: Decimal) -> str | None:
    """Provide clear human instructions whenever external manual action is required."""
    if action_type == "auto_transfer":
        return (
            f"Log in to your bank or UPI app and set up a recurring transfer of INR {saving:,.2f} "
            f"aligned with '{title}'. FinPilot AI does not debit accounts."
        )
    if action_type == "freeze_subscription":
        return (
            f"Open your {category} billing or merchant portal and pause/cancel the recurring subscription "
            f"for '{title}' (est. saving INR {saving:,.2f}/mo)."
        )
    if action_type == "negotiate_bill":
        return (
            f"Contact your {category} provider to request a lower plan or retention discount "
            f"targeting INR {saving:,.2f}/mo."
        )
    return None


def validate_and_ground_proposed_plan(
    raw_plan: dict[str, Any],
    financial_context: dict[str, Any],
    analysis: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Validate LLM-generated action steps against real PostgreSQL metrics and prevent double counting."""
    errors: list[str] = []

    raw_steps = raw_plan.get("steps") or []
    if not isinstance(raw_steps, list) or not raw_steps:
        return raw_plan, ["Generated plan contained zero actionable steps."]

    summary = financial_context.get("summary") or {}
    spending = financial_context.get("spending") or {}
    opportunities = financial_context.get("opportunities") or {}

    total_balance = _q(summary.get("totalBalance", "0.00"))
    monthly_income = _q(summary.get("monthlyIncome", "0.00"))
    monthly_expenses = _q(summary.get("monthlyExpenses", "0.00"))
    monthly_savings = _q(summary.get("monthlySavings", "0.00"))

    spend_by_category: dict[str, Decimal] = {
        str(c["category"]): _q(c["amount"])
        for c in (spending.get("categories") or [])
        if "category" in c and "amount" in c
    }
    max_cap_by_category: dict[str, Decimal] = {
        str(o["category"]): _q(o["maxRecommendedMonthlyReduction"])
        for o in (opportunities.get("opportunities") or [])
        if "category" in o and "maxRecommendedMonthlyReduction" in o
    }

    # Global ceiling across all steps: never allow total estimated savings to exceed
    # realistic financial headroom (expenses + positive savings, or available balance if expenses=0).
    max_total_headroom = _q(
        max(
            Decimal("0.00"),
            monthly_expenses + max(Decimal("0.00"), monthly_savings),
            total_balance if (monthly_income == 0 and monthly_expenses == 0) else Decimal("0.00"),
        )
    )
    if max_total_headroom <= Decimal("0.00"):
        return raw_plan, ["Insufficient positive cashflow or balance to ground estimated savings."]

    remaining_category_allowance: dict[str, Decimal] = dict(spend_by_category)
    seen_fingerprints: set[tuple[str, str]] = set()
    validated_steps: list[dict[str, Any]] = []
    running_total = Decimal("0.00")

    for idx, step in enumerate(raw_steps[:6], start=1):
        title = str(step.get("title") or "").strip()
        description = str(step.get("description") or "").strip()
        action_type = str(step.get("actionType") or step.get("action_type") or "").strip()
        category = str(step.get("category") or "General").strip()
        impact_badge = str(step.get("impactBadge") or step.get("impact_badge") or "Medium").strip()

        if not title or not description:
            errors.append(f"Step {idx} is missing required title or description.")
            continue

        if contains_forbidden_instruction(title) or contains_forbidden_instruction(description):
            errors.append(f"Step {idx} ('{title}') violated execution safety policies.")
            continue

        if action_type not in ALLOWED_ACTION_TYPES:
            errors.append(f"Step {idx} uses disallowed action_type '{action_type}'.")
            continue

        if category not in ALLOWED_CATEGORIES:
            category = "General"
        if impact_badge not in ALLOWED_IMPACT_BADGES:
            impact_badge = "Medium"

        try:
            raw_saving = _q(step.get("estimatedSaving") or step.get("estimated_saving") or "0.00")
        except Exception:
            errors.append(f"Step {idx} has non-numeric estimatedSaving.")
            continue

        if raw_saving <= Decimal("0.00"):
            errors.append(f"Step {idx} must propose positive estimated savings.")
            continue

        # Prevent double counting two steps claiming savings from the same category/action pair.
        fingerprint = (category, action_type)
        if fingerprint in seen_fingerprints:
            continue
        seen_fingerprints.add(fingerprint)

        # Ground savings against actual category spend or general surplus headroom.
        capped_saving = raw_saving
        if action_type != "auto_transfer" and category in remaining_category_allowance:
            cat_spend = remaining_category_allowance[category]
            safe_cat_cap = max_cap_by_category.get(category, _q(cat_spend * Decimal("0.50")))
            allowed_here = max(Decimal("0.00"), min(cat_spend, safe_cat_cap))
            if allowed_here <= Decimal("0.00"):
                continue
            capped_saving = min(capped_saving, allowed_here)
            remaining_category_allowance[category] = _q(
                max(Decimal("0.00"), cat_spend - capped_saving)
            )
        elif action_type == "auto_transfer":
            transfer_ceiling = max(
                Decimal("0.00"),
                monthly_savings if monthly_savings > 0 else _q(total_balance * Decimal("0.25")),
            )
            if transfer_ceiling <= Decimal("0.00"):
                continue
            capped_saving = min(capped_saving, transfer_ceiling)

        remaining_global = _q(max(Decimal("0.00"), max_total_headroom - running_total))
        capped_saving = _q(min(capped_saving, remaining_global))
        if capped_saving <= Decimal("0.00"):
            continue

        running_total = _q(running_total + capped_saving)
        exec_mode, is_manual, _ = get_execution_mode(action_type)
        manual_instr = (
            str(step.get("manualInstructions") or step.get("manual_instructions") or "").strip()
            or default_manual_instructions(action_type, title, category, capped_saving)
        )

        validated_steps.append(
            {
                "stepOrder": len(validated_steps) + 1,
                "title": title[:180],
                "description": description[:600],
                "estimatedSaving": str(capped_saving),
                "category": category,
                "actionType": action_type,
                "impactBadge": impact_badge,
                "executionMode": exec_mode,
                "manualActionRequired": is_manual,
                "manualInstructions": manual_instr,
            }
        )

    if not validated_steps:
        if not errors:
            errors.append("No action steps passed grounded PostgreSQL financial bounds.")
        return raw_plan, errors

    validated_plan = {
        "goalTitle": str(raw_plan.get("goalTitle") or raw_plan.get("goal_title") or "AI Optimization Plan")[:180],
        "objective": str(raw_plan.get("objective") or "")[:500],
        "timeframe": str(raw_plan.get("timeframe") or "30 Days")[:80],
        "summary": str(raw_plan.get("summary") or "Grounded optimization plan requiring human approval.")[:1200],
        "identifiedProblems": [
            str(p)[:240]
            for p in (raw_plan.get("identifiedProblems") or raw_plan.get("identified_problems") or [])
            if str(p).strip()
        ][:6],
        "expectedImpact": str(raw_plan.get("expectedImpact") or raw_plan.get("expected_impact") or f"Estimated monthly savings potential of INR {running_total:,.2f} pending your approval.")[:400],
        "targetSavings": str(running_total),
        "steps": validated_steps,
    }
    return validated_plan, []


def classify_plan_risk(
    validated_plan: dict[str, Any],
    financial_context: dict[str, Any],
) -> dict[str, Any]:
    """Determine risk tier and policy compliance for a validated financial plan."""
    summary = financial_context.get("summary") or {}
    emergency = financial_context.get("emergency") or {}

    monthly_income = _q(summary.get("monthlyIncome", "0.00"))
    monthly_expenses = _q(summary.get("monthlyExpenses", "0.00"))
    total_balance = _q(summary.get("totalBalance", "0.00"))
    reserve_days = int(emergency.get("emergencyReserveDays", 0) or 0)

    target_savings = _q(validated_plan.get("targetSavings", "0.00"))
    steps = validated_plan.get("steps") or []
    external_steps = [s for s in steps if s.get("manualActionRequired")]

    reasons: list[str] = []
    policy_violations: list[str] = []
    risk_level = "low"

    if target_savings <= Decimal("0.00"):
        policy_violations.append("Plan target savings must be greater than zero.")

    if contains_forbidden_instruction(validated_plan.get("summary")) or contains_forbidden_instruction(
        validated_plan.get("objective")
    ):
        policy_violations.append("Objective or summary contains disallowed execution directives.")

    if monthly_income > Decimal("0.00") and target_savings > _q(monthly_income * Decimal("0.50")):
        risk_level = "high"
        reasons.append("Target savings exceed 50% of current monthly income.")
    elif monthly_income == Decimal("0.00") and target_savings > total_balance:
        risk_level = "high"
        reasons.append("No active monthly income recorded; target exceeds total balance.")

    if reserve_days < 14 and any(s.get("actionType") == "auto_transfer" for s in steps):
        risk_level = "high"
        reasons.append("Emergency reserve is below 14 days while proposing recurring transfers.")

    if risk_level != "high":
        if external_steps or (
            monthly_expenses > Decimal("0.00") and target_savings > _q(monthly_expenses * Decimal("0.25"))
        ):
            risk_level = "medium"
            if external_steps:
                reasons.append(
                    f"Contains {len(external_steps)} external action(s) requiring manual provider execution."
                )
            else:
                reasons.append("Targets more than 25% of monthly expenses.")
        else:
            reasons.append("Purely advisory budget caps within current cashflow headroom.")

    return {
        "riskLevel": risk_level,
        "reasons": reasons,
        "requiresApproval": True,
        "externalManualStepsCount": len(external_steps),
        "policyViolations": policy_violations,
    }


async def validate_step_execution_policy(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    plan: ActionPlan,
    step: ActionPlanStep,
) -> tuple[str, bool, str]:
    """Enforce identical HITL & policy checks across all execution routes."""
    if step.action_type not in ALLOWED_ACTION_TYPES:
        raise AppException(
            message=f"Action type '{step.action_type}' is not allowed for execution.",
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="policy_violation",
        )
    if step.estimated_saving < Decimal("0.00"):
        raise AppException(
            message="Invalid negative savings estimate on action step.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="invalid_action_step",
        )
    if contains_forbidden_instruction(step.title) or contains_forbidden_instruction(step.description):
        raise AppException(
            message="Action step failed execution safety policy.",
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="policy_violation",
        )

    # Check if this plan is governed by a LangGraph AgentRun and enforce run-state guards.
    linked_run = await db.scalar(
        select(AgentRun).where(
            AgentRun.user_id == user_id,
            AgentRun.action_plan_id == plan.id,
        )
    )
    if linked_run is not None and linked_run.status in {"cancelled", "rejected", "failed"}:
        raise AppException(
            message=f"Cannot execute steps on a plan whose agent run is '{linked_run.status}'.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="agent_run_not_executable",
        )

    return get_execution_mode(step.action_type)
