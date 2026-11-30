"""LangGraph workflow nodes keeping DB transactions short and isolated from AI/HITL waits."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.agents.policies import (
    classify_plan_risk,
    contains_forbidden_instruction,
    validate_and_ground_proposed_plan,
)
from app.agents.prompts import (
    AGENT_SYSTEM_INSTRUCTION,
    AgentActionPlanDraft,
    build_agent_plan_prompt,
)
from app.agents.state import AgentWorkflowState
from app.agents.tools import run_allowlisted_tool
from app.core.exceptions import AppException
from app.models.intelligence import ActionPlan, ActionPlanStep, AgentRun
from app.services import action_plan_service, audit_service
from app.services.gemini_service import GeminiService


def _append_node(state: AgentWorkflowState, node_name: str) -> list[str]:
    history = list(state.get("node_history") or [])
    history.append(node_name)
    return history


def _get_session_factory(config: RunnableConfig):
    configurable = config.get("configurable") or {}
    factory = configurable.get("session_factory")
    if factory is None:
        raise RuntimeError("LangGraph workflow requires 'session_factory' in configurable.")
    return factory


def _get_gemini(config: RunnableConfig) -> GeminiService:
    configurable = config.get("configurable") or {}
    gemini = configurable.get("gemini")
    if gemini is None:
        raise RuntimeError("LangGraph workflow requires 'gemini' service in configurable.")
    return gemini


async def retrieve_financial_context_node(
    state: AgentWorkflowState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Short read-only DB transaction fetching user-scoped metrics via allowlisted tools."""
    session_factory = _get_session_factory(config)
    user_id = uuid.UUID(str(state["user_id"]))

    async with session_factory() as db:
        summary = await run_allowlisted_tool("get_financial_summary", db, user_id)
        spending = await run_allowlisted_tool("analyze_spending_categories", db, user_id)
        cashflow = await run_allowlisted_tool("analyze_cashflow", db, user_id)
        unusual = await run_allowlisted_tool("identify_unusual_transactions", db, user_id)
        goals = await run_allowlisted_tool("evaluate_savings_goals", db, user_id)
        emergency = await run_allowlisted_tool("calculate_emergency_reserve", db, user_id)
        opportunities = await run_allowlisted_tool("identify_savings_opportunities", db, user_id)
        budget = await run_allowlisted_tool("calculate_budget_recommendations", db, user_id)
        alerts = await run_allowlisted_tool("retrieve_financial_alerts", db, user_id)
        expense_forecast = await run_allowlisted_tool("get_expense_forecast", db, user_id)
        ml_anomalies = await run_allowlisted_tool("get_anomaly_predictions", db, user_id)
        recurring = await run_allowlisted_tool("get_recurring_expenses", db, user_id)
        ml_budgets = await run_allowlisted_tool("get_budget_recommendations", db, user_id)
        goal_projections = await run_allowlisted_tool("get_goal_projections", db, user_id)
        financial_health = await run_allowlisted_tool("get_financial_health_score", db, user_id)
        await db.rollback()

    return {
        "current_node": "retrieve_financial_context",
        "node_history": _append_node(state, "retrieve_financial_context"),
        "financial_context": {
            "summary": summary,
            "spending": spending,
            "cashflow": cashflow,
            "unusual": unusual,
            "goals": goals,
            "emergency": emergency,
            "opportunities": opportunities,
            "budget": budget,
            "alerts": alerts,
            "expenseForecast": expense_forecast,
            "anomalyPredictions": ml_anomalies,
            "recurringExpenses": recurring,
            "mlBudgetRecommendations": ml_budgets,
            "goalProjections": goal_projections,
            "financialHealth": financial_health,
        },
    }


async def analyze_finances_node(state: AgentWorkflowState) -> dict[str, Any]:
    """Pure Decimal analysis identifying insufficient data or actionable financial insights."""
    ctx = state.get("financial_context") or {}
    summary = ctx.get("summary") or {}
    goals = ctx.get("goals") or {}
    opportunities = ctx.get("opportunities") or {}
    unusual = ctx.get("unusual") or {}
    emergency = ctx.get("emergency") or {}

    account_count = int(summary.get("accountCount", 0) or 0)
    total_balance = Decimal(str(summary.get("totalBalance", "0.00")))
    monthly_income = Decimal(str(summary.get("monthlyIncome", "0.00")))
    monthly_expenses = Decimal(str(summary.get("monthlyExpenses", "0.00")))
    goal_count = int(goals.get("goalCount", 0) or 0)

    if (
        account_count == 0
        and total_balance == Decimal("0.00")
        and monthly_income == Decimal("0.00")
        and monthly_expenses == Decimal("0.00")
        and goal_count == 0
    ):
        return {
            "current_node": "analyze_finances",
            "status": "insufficient_data",
            "insufficient_data": True,
            "insufficient_reason": (
                "No financial accounts, transactions, or savings goals exist for your profile yet. "
                "Add at least one account or transaction before generating an optimization plan."
            ),
            "analysis": {"hasFinancialData": False},
            "node_history": _append_node(state, "analyze_finances"),
        }

    problems: list[str] = []
    if int(emergency.get("emergencyReserveDays", 0) or 0) < 30 and monthly_expenses > 0:
        problems.append(
            f"Emergency reserve covers {emergency.get('emergencyReserveDays', 0)} days (below 30-day baseline)."
        )
    if int(unusual.get("anomalyCount", 0) or 0) > 0:
        problems.append(f"{unusual.get('anomalyCount')} anomalous spending transaction(s) detected.")
    if Decimal(str(summary.get("monthlySavings", "0.00"))) <= Decimal("0.00") and monthly_expenses > 0:
        problems.append("Monthly expenses match or exceed current monthly income.")
    if not problems:
        problems.append("Opportunity to optimize discretionary spending and accelerate goal funding.")

    ml_health = ctx.get("financialHealth") or {}
    ml_forecast = ctx.get("expenseForecast") or {}
    ml_recurring = ctx.get("recurringExpenses") or {}
    ml_anomalies = ctx.get("anomalyPredictions") or {}

    return {
        "current_node": "analyze_finances",
        "insufficient_data": False,
        "insufficient_reason": None,
        "analysis": {
            "hasFinancialData": True,
            "identifiedProblems": problems,
            "safeMonthlyCapacity": opportunities.get("combinedSafeMonthlyCapacity", "0.00"),
            "discretionaryOpportunities": opportunities.get("opportunities", []),
            "financialHealthScore": ml_health.get("overallScore"),
            "nextMonthExpenseForecast": ml_forecast.get("nextMonthExpense"),
            "recurringCommitments": ml_recurring.get("estimatedMonthlyCommitments"),
            "mlAnomalyCount": len(ml_anomalies.get("anomalies") or []),
        },
        "node_history": _append_node(state, "analyze_finances"),
    }


async def generate_action_plan_node(
    state: AgentWorkflowState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Call Gemini outside any DB transaction/lock to draft a structured optimization plan."""
    objective = str(state.get("objective") or "").strip()
    if contains_forbidden_instruction(objective) or contains_forbidden_instruction(
        state.get("revision_feedback")
    ):
        return {
            "current_node": "generate_action_plan",
            "status": "failed",
            "policy_violations": ["Prompt rejected by financial execution safety policy."],
            "error_code": "policy_violation",
            "error_message": "Objective contains disallowed execution or bypass directives.",
            "node_history": _append_node(state, "generate_action_plan"),
        }

    gemini = _get_gemini(config)
    prompt = build_agent_plan_prompt(
        objective=objective,
        financial_context=state.get("financial_context") or {},
        analysis=state.get("analysis") or {},
        revision_feedback=state.get("revision_feedback"),
        validation_errors=state.get("validation_errors"),
    )

    try:
        draft = await gemini.generate_structured_reply(
            system_instruction=AGENT_SYSTEM_INSTRUCTION,
            user_payload=prompt,
            response_schema=AgentActionPlanDraft,
        )
    except AppException as exc:
        return {
            "current_node": "generate_action_plan",
            "status": "failed",
            "error_code": exc.error_code,
            "error_message": exc.message,
            "node_history": _append_node(state, "generate_action_plan"),
        }

    raw_plan = {
        "goalTitle": draft.goal_title,
        "objective": objective,
        "timeframe": draft.timeframe,
        "summary": draft.summary,
        "identifiedProblems": draft.identified_problems,
        "expectedImpact": draft.expected_impact,
        "steps": [
            {
                "title": s.title,
                "description": s.description,
                "estimatedSaving": f"{s.estimated_saving:.2f}",
                "category": s.category,
                "actionType": s.action_type,
                "impactBadge": s.impact_badge,
                "manualInstructions": s.manual_instructions,
            }
            for s in draft.steps
        ],
    }

    return {
        "current_node": "generate_action_plan",
        "proposed_plan": raw_plan,
        "error_code": None,
        "error_message": None,
        "node_history": _append_node(state, "generate_action_plan"),
    }


async def validate_calculations_node(state: AgentWorkflowState) -> dict[str, Any]:
    """Validate and clamp Gemini estimates deterministically against PostgreSQL balances."""
    if state.get("error_code"):
        return {
            "current_node": "validate_calculations",
            "node_history": _append_node(state, "validate_calculations"),
        }

    validated_plan, errors = validate_and_ground_proposed_plan(
        state.get("proposed_plan") or {},
        state.get("financial_context") or {},
        state.get("analysis") or {},
    )

    retries = int(state.get("validation_retries") or 0)
    if errors:
        return {
            "current_node": "validate_calculations",
            "validation_errors": errors,
            "validation_retries": retries + 1,
            "error_code": "validation_failed" if retries + 1 >= 2 else None,
            "error_message": "; ".join(errors) if retries + 1 >= 2 else None,
            "status": "failed" if retries + 1 >= 2 else str(state.get("status") or "running"),
            "node_history": _append_node(state, "validate_calculations"),
        }

    return {
        "current_node": "validate_calculations",
        "proposed_plan": validated_plan,
        "validation_errors": [],
        "node_history": _append_node(state, "validate_calculations"),
    }


async def evaluate_risk_node(state: AgentWorkflowState) -> dict[str, Any]:
    """Classify risk level and check hard safety/policy rules."""
    risk = classify_plan_risk(
        state.get("proposed_plan") or {},
        state.get("financial_context") or {},
    )
    violations = list(risk.get("policyViolations") or [])
    return {
        "current_node": "evaluate_risk",
        "risk_assessment": risk,
        "policy_violations": violations,
        "status": "failed" if violations else str(state.get("status") or "running"),
        "error_code": "policy_violation" if violations else None,
        "error_message": "; ".join(violations) if violations else None,
        "node_history": _append_node(state, "evaluate_risk"),
    }


async def persist_plan_node(
    state: AgentWorkflowState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Persist validated ActionPlan + steps in a short PostgreSQL write transaction."""
    session_factory = _get_session_factory(config)
    user_id = uuid.UUID(str(state["user_id"]))
    run_id = uuid.UUID(str(state["run_id"]))
    proposed = state.get("proposed_plan") or {}
    plan_version = int(state.get("plan_version") or 1)
    prior_plan_id = state.get("persisted_plan_id")

    async with session_factory() as db:
        # Invalidate any unexecuted steps on an earlier plan version during revision.
        if prior_plan_id:
            prev_plan = await db.scalar(
                select(ActionPlan)
                .options(selectinload(ActionPlan.steps))
                .where(
                    ActionPlan.id == uuid.UUID(str(prior_plan_id)),
                    ActionPlan.user_id == user_id,
                )
                .with_for_update()
            )
            if prev_plan is not None:
                for prev_step in prev_plan.steps:
                    if prev_step.status in {"pending", "approved"}:
                        prev_step.status = "dismissed"
                prev_plan.status = "completed"

        plan = ActionPlan(
            user_id=user_id,
            goal_title=str(proposed.get("goalTitle") or "AI Action Plan")[:180],
            target_savings=Decimal(str(proposed.get("targetSavings") or "0.00")),
            timeframe=str(proposed.get("timeframe") or "30 Days")[:80],
            summary=str(proposed.get("summary") or "Generated by FinPilot Action Agent"),
            status="active",
            is_demo=False,
        )
        db.add(plan)
        await db.flush()

        created_step_ids: list[str] = []
        enriched_steps: list[dict[str, Any]] = []
        for step_dict in proposed.get("steps") or []:
            step = ActionPlanStep(
                plan_id=plan.id,
                step_order=int(step_dict["stepOrder"]),
                title=str(step_dict["title"])[:180],
                description=str(step_dict["description"]),
                estimated_saving=Decimal(str(step_dict["estimatedSaving"])),
                category=str(step_dict["category"]),
                status="pending",
                action_type=str(step_dict["actionType"]),
                impact_badge=str(step_dict["impactBadge"]),
            )
            db.add(step)
            await db.flush()
            sid = str(step.id)
            created_step_ids.append(sid)
            enriched_steps.append({**step_dict, "id": sid, "status": "pending"})

        proposed["steps"] = enriched_steps
        proposed["planId"] = str(plan.id)
        proposed["planVersion"] = plan_version

        run_row = await db.scalar(
            select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == user_id)
        )
        if run_row is not None:
            run_row.action_plan_id = plan.id
            run_row.plan_version = plan_version
            run_row.proposed_plan = proposed
            run_row.risk_assessment = state.get("risk_assessment")

        audit_service.record_audit_event(
            db,
            user_id=user_id,
            event_type="agent_plan_persisted",
            entity_type="action_plan",
            entity_id=plan.id,
            payload={
                "run_id": str(run_id),
                "plan_version": plan_version,
                "target_savings": str(plan.target_savings),
                "step_count": len(created_step_ids),
            },
        )
        await db.commit()

    return {
        "current_node": "persist_plan",
        "persisted_plan_id": str(plan.id),
        "step_ids": created_step_ids,
        "proposed_plan": proposed,
        "node_history": _append_node(state, "persist_plan"),
    }


async def human_approval_interrupt_node(state: AgentWorkflowState) -> dict[str, Any]:
    """Pause graph cleanly via LangGraph interrupt() with zero open DB locks."""
    proposed = state.get("proposed_plan") or {}
    risk = state.get("risk_assessment") or {}
    plan_version = int(state.get("plan_version") or 1)

    approval_payload = {
        "runId": state.get("run_id"),
        "planId": state.get("persisted_plan_id"),
        "planVersion": plan_version,
        "riskLevel": risk.get("riskLevel", "medium"),
        "riskReasons": risk.get("reasons", []),
        "targetSavings": proposed.get("targetSavings", "0.00"),
        "steps": proposed.get("steps", []),
        "message": "Explicit human approval is required before recording step approvals.",
    }

    resume_value = interrupt(approval_payload)
    decision = resume_value if isinstance(resume_value, dict) else {"decision": "cancel"}
    action = str(decision.get("decision") or "cancel").lower()

    if action == "revise":
        next_revision = int(state.get("revision_count") or 0) + 1
        return {
            "current_node": "human_approval_interrupt",
            "approval_payload": approval_payload,
            "human_decision": decision,
            "revision_feedback": str(decision.get("feedback") or "Refine action steps."),
            "revision_count": next_revision,
            "plan_version": int(state.get("plan_version") or 1) + 1,
            "validation_retries": 0,
            "validation_errors": [],
            "status": "running",
            "node_history": _append_node(state, "human_approval_interrupt"),
        }

    return {
        "current_node": "human_approval_interrupt",
        "approval_payload": approval_payload,
        "human_decision": decision,
        "node_history": _append_node(state, "human_approval_interrupt"),
    }


async def execute_approved_actions_node(
    state: AgentWorkflowState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Execute ONLY explicitly approved steps via action_plan_service with revalidation."""
    session_factory = _get_session_factory(config)
    user_id = uuid.UUID(str(state["user_id"]))
    plan_id = uuid.UUID(str(state["persisted_plan_id"]))
    decision = state.get("human_decision") or {}

    decision_plan_version = int(decision.get("plan_version") or 0)
    if decision_plan_version != int(state.get("plan_version") or 1):
        return {
            "current_node": "execute_approved_actions",
            "status": "failed",
            "error_code": "stale_approval",
            "error_message": "Approval does not match the active revised plan version.",
            "node_history": _append_node(state, "execute_approved_actions"),
        }

    approved_ids = [str(x) for x in (decision.get("approved_step_ids") or [])]
    rejected_ids = [str(x) for x in (decision.get("rejected_step_ids") or [])]
    valid_step_ids = set(state.get("step_ids") or [])

    results: list[dict[str, Any]] = []
    exec_error: tuple[str, str] | None = None

    async with session_factory() as db:
        for sid in approved_ids:
            if sid not in valid_step_ids:
                exec_error = ("invalid_step_id", f"Step {sid} does not belong to this plan version.")
                break
            try:
                res = await action_plan_service.execute_action_step(
                    db,
                    user_id,
                    plan_id,
                    uuid.UUID(sid),
                )
                results.append(res.model_dump(by_alias=True, mode="json"))
            except AppException as exc:
                exec_error = (exc.error_code, exc.message)
                break

        if exec_error is None:
            for sid in rejected_ids:
                if sid not in valid_step_ids or sid in approved_ids:
                    continue
                try:
                    await action_plan_service.dismiss_action_step(
                        db,
                        user_id,
                        plan_id,
                        uuid.UUID(sid),
                    )
                    results.append(
                        {
                            "planId": str(plan_id),
                            "stepId": sid,
                            "status": "dismissed",
                            "manualActionRequired": False,
                            "realizedSaving": "0.00",
                            "message": "Step dismissed by human reviewer.",
                        }
                    )
                except AppException:
                    continue

    if exec_error is not None:
        return {
            "current_node": "execute_approved_actions",
            "execution_results": results,
            "status": "failed",
            "error_code": exec_error[0],
            "error_message": exec_error[1],
            "node_history": _append_node(state, "execute_approved_actions"),
        }

    return {
        "current_node": "execute_approved_actions",
        "execution_results": results,
        "status": "completed",
        "node_history": _append_node(state, "execute_approved_actions"),
    }


async def audit_results_node(
    state: AgentWorkflowState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Record terminal workflow audit entry & synchronize ActionPlan statuses for reject/cancel."""
    session_factory = _get_session_factory(config)
    user_id = uuid.UUID(str(state["user_id"]))
    run_id = uuid.UUID(str(state["run_id"]))
    decision = state.get("human_decision") or {}
    decision_type = str(decision.get("decision") or "")

    final_status = str(state.get("status") or "completed")
    if state.get("error_code"):
        final_status = "failed"
    elif decision_type == "reject":
        final_status = "rejected"
    elif decision_type == "cancel":
        final_status = "cancelled"
    elif state.get("execution_results"):
        final_status = "completed"

    plan_id_str = state.get("persisted_plan_id")
    async with session_factory() as db:
        if plan_id_str and final_status in {"rejected", "cancelled"}:
            plan = await db.scalar(
                select(ActionPlan)
                .options(selectinload(ActionPlan.steps))
                .where(
                    ActionPlan.id == uuid.UUID(plan_id_str),
                    ActionPlan.user_id == user_id,
                )
                .with_for_update()
            )
            if plan is not None:
                for step in plan.steps:
                    if step.status in {"pending", "approved"}:
                        step.status = "dismissed"
                plan.status = "completed"

        audit_service.record_audit_event(
            db,
            user_id=user_id,
            event_type="agent_run_finalized",
            entity_type="agent_run",
            entity_id=run_id,
            payload={
                "status": final_status,
                "plan_version": int(state.get("plan_version") or 1),
                "approved_count": len(state.get("execution_results") or []),
                "error_code": state.get("error_code"),
                "recorded_at": datetime.now(UTC).isoformat(),
            },
        )
        await db.commit()

    return {
        "current_node": "audit_results",
        "status": final_status,
        "audit_recorded": True,
        "node_history": _append_node(state, "audit_results"),
    }


async def final_summary_node(state: AgentWorkflowState) -> dict[str, Any]:
    """Generate final grounded Decimal summary without modifying financial balances."""
    status_val = str(state.get("status") or "completed")
    if status_val == "insufficient_data":
        summary_text = str(state.get("insufficient_reason") or "Insufficient financial data.")
    elif status_val == "failed":
        summary_text = f"Agent workflow halted: {state.get('error_message') or 'Validation or policy failure.'}"
    elif status_val in {"rejected", "cancelled"}:
        summary_text = (
            f"Agent workflow was {status_val} before execution. No account balances were altered."
        )
    else:
        results = state.get("execution_results") or []
        est_total = sum(
            (Decimal(str(r.get("estimatedSaving") or "0.00")) for r in results if "step" in r),
            Decimal("0.00"),
        )
        manual_count = sum(1 for r in results if r.get("manualActionRequired"))
        summary_text = (
            f"Recorded {len(results)} human decision(s). Projected estimated monthly savings: "
            f"INR {est_total:,.2f}; realized ledger savings: INR 0.00. "
            f"{manual_count} step(s) require manual external provider completion."
        )

    return {
        "current_node": "final_summary",
        "final_summary": summary_text,
        "node_history": _append_node(state, "final_summary"),
    }
