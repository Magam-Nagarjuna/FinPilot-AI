"""Idempotent demo data seeder for FinPilot AI."""

from __future__ import annotations

import asyncio
import os
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.security import hash_password
from app.models import (
    ActionPlan,
    ActionPlanStep,
    Alert,
    FinancialAccount,
    SavingsGoal,
    Transaction,
    User,
)

DEMO_NAMESPACE = uuid.UUID("6b9f1d24-8e2a-4b4e-9c12-10a20b30c40d")
DEMO_USER_EMAIL = "demo@finpilot.ai"


def _demo_id(key: str) -> uuid.UUID:
    """Generate deterministic UUIDv5 identifiers for idempotent demo seeding."""
    return uuid.uuid5(DEMO_NAMESPACE, key)


def _generate_non_privileged_demo_hash() -> str:
    """Create a salted scrypt hash using optional dev env var or ephemeral secret."""
    if settings.APP_ENV.lower() == "development":
        dev_password = os.getenv("DEMO_USER_PASSWORD", "").strip()
        if dev_password:
            return hash_password(dev_password)
    return hash_password(os.urandom(32).hex())


@dataclass(frozen=True)
class SeedSummary:
    """Counts of newly created vs already-present demo records."""

    created_users: int = 0
    created_accounts: int = 0
    created_transactions: int = 0
    created_goals: int = 0
    created_action_plans: int = 0
    created_steps: int = 0
    created_alerts: int = 0


async def seed_demo_data(session: AsyncSession) -> SeedSummary:
    """Seed isolated demo records idempotently without duplicating existing rows."""
    created_users = 0
    created_accounts = 0
    created_transactions = 0
    created_goals = 0
    created_action_plans = 0
    created_steps = 0
    created_alerts = 0

    user_id = _demo_id("user:demo")
    existing_user = await session.scalar(select(User).where(User.email == DEMO_USER_EMAIL))
    if existing_user is None:
        existing_user = User(
            id=user_id,
            email=DEMO_USER_EMAIL,
            hashed_password=_generate_non_privileged_demo_hash(),
            full_name="FinPilot Demo Account",
            plan_label="Student & Creator Demo Plan",
            role="user",
            credit_score=785,
            is_active=True,
            is_demo=True,
        )
        session.add(existing_user)
        await session.flush()
        created_users += 1
    else:
        user_id = existing_user.id

    account_specs = [
        ("HDFC Bank", "bank", Decimal("42450.00")),
        ("UPI / GPay", "upi", Decimal("12000.00")),
        ("ICICI Savings", "savings", Decimal("11500.00")),
        ("Cash / Pocket", "cash", Decimal("2500.00")),
    ]
    account_ids: dict[str, uuid.UUID] = {}
    for name, acc_type, balance in account_specs:
        acc_id = _demo_id(f"account:{name}")
        existing_acc = await session.scalar(
            select(FinancialAccount).where(
                FinancialAccount.user_id == user_id,
                FinancialAccount.name == name,
            )
        )
        if existing_acc is None:
            existing_acc = FinancialAccount(
                id=acc_id,
                user_id=user_id,
                name=name,
                account_type=acc_type,
                currency="INR",
                current_balance=balance,
                is_demo=True,
            )
            session.add(existing_acc)
            created_accounts += 1
        account_ids[name] = existing_acc.id
    await session.flush()

    tx_specs = [
        (
            "tx-1",
            "Swiggy Gourmet Dinner & Desserts",
            "Food & Dining",
            Decimal("1450.00"),
            "expense",
            date(2026, 10, 12),
            "UPI / GPay",
            "completed",
            True,
            0.86,
            "65% higher than your average food order (demo)",
        ),
        (
            "tx-2",
            "Freelance UI/UX Design Stipend",
            "Freelance / Income",
            Decimal("25000.00"),
            "income",
            date(2026, 10, 10),
            "HDFC Bank",
            "completed",
            False,
            None,
            None,
        ),
        (
            "tx-3",
            "Hostel PG Rent & Maintenance",
            "Housing & Rent",
            Decimal("11500.00"),
            "expense",
            date(2026, 10, 5),
            "HDFC Bank",
            "completed",
            False,
            None,
            None,
        ),
        (
            "tx-4",
            "Blinkit Grocery & Midnight Munchies",
            "Food & Dining",
            Decimal("680.00"),
            "expense",
            date(2026, 10, 8),
            "UPI / GPay",
            "completed",
            False,
            None,
            None,
        ),
        (
            "tx-5",
            "Duplicate Netflix 4K Subscription",
            "Entertainment",
            Decimal("649.00"),
            "expense",
            date(2026, 10, 6),
            "ICICI Savings",
            "flagged",
            True,
            0.91,
            "Recurring charge detected with 0 watch hours this month (demo)",
        ),
        (
            "tx-6",
            "Zomato Cafe Meetup",
            "Food & Dining",
            Decimal("520.00"),
            "expense",
            date(2026, 10, 4),
            "UPI / GPay",
            "completed",
            False,
            None,
            None,
        ),
        (
            "tx-7",
            "Amazon Tech Books & Arduino Kit",
            "Education & Books",
            Decimal("2190.00"),
            "expense",
            date(2026, 10, 3),
            "HDFC Bank",
            "completed",
            False,
            None,
            None,
        ),
        (
            "tx-8",
            "Metro Smart Card Auto-recharge",
            "Transport",
            Decimal("800.00"),
            "expense",
            date(2026, 10, 2),
            "UPI / GPay",
            "completed",
            False,
            None,
            None,
        ),
        (
            "tx-9",
            "College Research Grant Disbursement",
            "Freelance / Income",
            Decimal("20000.00"),
            "income",
            date(2026, 10, 1),
            "HDFC Bank",
            "completed",
            False,
            None,
            None,
        ),
        (
            "tx-10",
            "Gym & Protein Supplement Membership",
            "Health & Fitness",
            Decimal("2400.00"),
            "expense",
            date(2026, 9, 28),
            "ICICI Savings",
            "completed",
            False,
            None,
            None,
        ),
        (
            "tx-11",
            "Zara Festive Sale Jacket",
            "Shopping",
            Decimal("4890.00"),
            "expense",
            date(2026, 9, 25),
            "HDFC Bank",
            "completed",
            True,
            0.79,
            "Unplanned impulse shopping surge (demo)",
        ),
        (
            "tx-12",
            "Zerodha Nifty 50 Index Fund SIP",
            "Investments",
            Decimal("3500.00"),
            "expense",
            date(2026, 9, 20),
            "HDFC Bank",
            "completed",
            False,
            None,
            None,
        ),
    ]

    for key, title, cat, amount, tx_type, occurred, acc_name, tx_status, is_anom, score, reason in tx_specs:
        tx_id = _demo_id(f"tx:{key}")
        existing_tx = await session.get(Transaction, tx_id)
        if existing_tx is None:
            session.add(
                Transaction(
                    id=tx_id,
                    user_id=user_id,
                    account_id=account_ids[acc_name],
                    title=title,
                    category=cat,
                    amount=amount,
                    type=tx_type,
                    occurred_on=occurred,
                    status=tx_status,
                    is_anomaly=is_anom,
                    anomaly_score=score,
                    anomaly_reason=reason,
                    is_demo=True,
                )
            )
            created_transactions += 1

    goal_specs = [
        (
            "goal-1",
            "MacBook M3 Pro for Hackathons",
            Decimal("140000.00"),
            Decimal("92000.00"),
            date(2026, 12, 31),
            "Hardware",
            "Laptop",
            "#8b5cf6",
            Decimal("15000.00"),
        ),
        (
            "goal-2",
            "Emergency Buffer Fund (3 Months)",
            Decimal("60000.00"),
            Decimal("48500.00"),
            date(2026, 11, 30),
            "Security",
            "ShieldCheck",
            "#06b6d4",
            Decimal("6000.00"),
        ),
        (
            "goal-3",
            "Goa Tech Retreat with Batchmates",
            Decimal("25000.00"),
            Decimal("11200.00"),
            date(2027, 1, 15),
            "Travel",
            "Palmtree",
            "#f59e0b",
            Decimal("4500.00"),
        ),
        (
            "goal-4",
            "AWS Solutions Architect Certifications",
            Decimal("16000.00"),
            Decimal("14000.00"),
            date(2026, 10, 30),
            "Career",
            "GraduationCap",
            "#10b981",
            Decimal("2000.00"),
        ),
    ]

    for key, name, target, current, deadline, cat, icon, color, monthly in goal_specs:
        goal_id = _demo_id(f"goal:{key}")
        existing_goal = await session.get(SavingsGoal, goal_id)
        if existing_goal is None:
            session.add(
                SavingsGoal(
                    id=goal_id,
                    user_id=user_id,
                    name=name,
                    target_amount=target,
                    current_amount=current,
                    deadline=deadline,
                    category=cat,
                    icon=icon,
                    color=color,
                    monthly_contribution_target=monthly,
                    is_demo=True,
                )
            )
            created_goals += 1

    plan_id = _demo_id("plan:save-5000")
    existing_plan = await session.get(ActionPlan, plan_id)
    if existing_plan is None:
        session.add(
            ActionPlan(
                id=plan_id,
                user_id=user_id,
                goal_title="Save ₹5,000 Extra This Month (Demo Plan)",
                target_savings=Decimal("5000.00"),
                timeframe="Next 20 Days",
                summary=(
                    "FinPilot AI calculated 3 estimated behavioral optimizations across dining, "
                    "unused streaming, and micro-sweeps. Projected savings do not alter balances."
                ),
                status="in_progress",
                is_demo=True,
            )
        )
        await session.flush()
        created_action_plans += 1

    step_specs = [
        (
            "step-1",
            1,
            "Pause Unused Netflix 4K Subscription",
            "Freeze automatic debit for the unused 4K plan. Switch to student tier or pause for 30 days.",
            Decimal("649.00"),
            "Entertainment",
            "pending",
            "freeze_subscription",
            "Quick Win",
        ),
        (
            "step-2",
            2,
            "Impose ₹350/day Swiggy/Zomato Smart Cap",
            "Prompt confirmation alert when a single dining order exceeds ₹350.",
            Decimal("2850.00"),
            "Food & Dining",
            "pending",
            "set_budget_cap",
            "High",
        ),
        (
            "step-3",
            3,
            "Smart Micro-sweep to Liquid Emergency Fund",
            "Round up UPI purchases to the nearest ₹50 and queue micro-sweep into emergency savings.",
            Decimal("1550.00"),
            "Investments",
            "pending",
            "auto_transfer",
            "Medium",
        ),
    ]

    for key, order, title, desc, est_saving, cat, step_status, action_type, badge in step_specs:
        step_id = _demo_id(f"step:{key}")
        existing_step = await session.get(ActionPlanStep, step_id)
        if existing_step is None:
            session.add(
                ActionPlanStep(
                    id=step_id,
                    plan_id=plan_id,
                    step_order=order,
                    title=title,
                    description=desc,
                    estimated_saving=est_saving,
                    category=cat,
                    status=step_status,
                    action_type=action_type,
                    impact_badge=badge,
                )
            )
            created_steps += 1

    alert_specs = [
        (
            "alert-1",
            "Food & Dining Limit Warning (Demo)",
            "You have exhausted 82% of your monthly dining budget in just 12 days.",
            "warning",
            False,
            "Cap Dining to ₹250/day",
            plan_id,
        ),
        (
            "alert-2",
            "Unused Subscription Detected (Demo)",
            "Netflix 4K (₹649/mo) has been charged, but 0 streams logged. Cancel or downgrade?",
            "alert",
            False,
            "Freeze Subscription",
            plan_id,
        ),
        (
            "alert-3",
            "Upcoming Bill: PG Room Electricity (Demo)",
            "₹1,420 due on Oct 16th. Auto-reserve is ready.",
            "info",
            True,
            None,
            None,
        ),
        (
            "alert-4",
            "High Savings Momentum! (Demo)",
            "Great job! You saved ₹3,200 more than last month. Consider boosting your SIP.",
            "tip",
            True,
            None,
            None,
        ),
    ]

    for key, title, msg, alert_type, is_read, action_label, linked_plan_id in alert_specs:
        alert_id = _demo_id(f"alert:{key}")
        existing_alert = await session.get(Alert, alert_id)
        if existing_alert is None:
            session.add(
                Alert(
                    id=alert_id,
                    user_id=user_id,
                    title=title,
                    message=msg,
                    type=alert_type,
                    is_read=is_read,
                    action_label=action_label,
                    action_plan_id=linked_plan_id,
                    is_demo=True,
                )
            )
            created_alerts += 1

    await session.commit()
    return SeedSummary(
        created_users=created_users,
        created_accounts=created_accounts,
        created_transactions=created_transactions,
        created_goals=created_goals,
        created_action_plans=created_action_plans,
        created_steps=created_steps,
        created_alerts=created_alerts,
    )


async def _main() -> None:
    async with AsyncSessionLocal() as session:
        summary = await seed_demo_data(session)
        print(
            "Demo seed complete:",
            f"users={summary.created_users}",
            f"accounts={summary.created_accounts}",
            f"transactions={summary.created_transactions}",
            f"goals={summary.created_goals}",
            f"plans={summary.created_action_plans}",
            f"steps={summary.created_steps}",
            f"alerts={summary.created_alerts}",
        )


if __name__ == "__main__":
    asyncio.run(_main())
