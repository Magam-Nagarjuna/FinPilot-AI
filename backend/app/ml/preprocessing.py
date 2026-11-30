"""Per-user PostgreSQL transaction & portfolio preprocessing with Decimal precision."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finance import FinancialAccount, GoalContribution, SavingsGoal, Transaction

TWO_DP = Decimal("0.01")

ESSENTIAL_CATEGORIES: frozenset[str] = frozenset(
    {
        "Housing & Rent",
        "Utilities",
        "Health & Fitness",
        "Education & Books",
        "Transport",
    }
)

DISCRETIONARY_CATEGORIES: frozenset[str] = frozenset(
    {
        "Food & Dining",
        "Shopping",
        "Entertainment",
    }
)

ALL_TX_CATEGORIES: tuple[str, ...] = (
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
)

_NORM_SPACE_RE = re.compile(r"\s+")
_NORM_STRIP_NUM_RE = re.compile(r"(?:#\d+|\b\d{4,}\b|[^a-z0-9\s&/-])")


def q_money(value: Decimal | int | float | str) -> Decimal:
    """Quantize any monetary figure cleanly to 2 decimal places."""
    return Decimal(str(value)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def normalize_description(title: str | None) -> str:
    """Clean and normalize merchant/bill descriptions for recurring pattern matching."""
    cleaned = (title or "").strip().lower()
    cleaned = _NORM_STRIP_NUM_RE.sub(" ", cleaned)
    cleaned = _NORM_SPACE_RE.sub(" ", cleaned).strip()
    return cleaned or "unknown"


@dataclass(frozen=True)
class PreprocessedUserDataset:
    """Isolated per-user chronological dataset excluding internal savings goal transfers."""

    user_id: uuid.UUID
    data_fingerprint: str
    accounts: list[dict[str, Any]]
    goals: list[dict[str, Any]]
    contributions: list[dict[str, Any]]
    ordinary_records: list[dict[str, Any]]
    full_df: pd.DataFrame
    expense_df: pd.DataFrame
    monthly_df: pd.DataFrame
    total_balance: Decimal
    latest_month_income: Decimal
    latest_month_expenses: Decimal


def build_preprocessed_dataset(
    *,
    user_id: uuid.UUID,
    accounts: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
    goals: list[dict[str, Any]],
    contributions: list[dict[str, Any]],
    goal_linked_tx_ids: set[uuid.UUID],
) -> PreprocessedUserDataset:
    """Construct clean, leakage-free DataFrames purely from authenticated user rows."""
    ordinary: list[dict[str, Any]] = []
    for raw in transactions:
        tx_id = raw["id"]
        if tx_id in goal_linked_tx_ids:
            # Exclude internal savings goal transfers from ordinary spending/cashflow.
            continue

        title = str(raw.get("title") or "").strip() or "Untitled Transaction"
        category = str(raw.get("category") or "General").strip()
        if category not in ALL_TX_CATEGORIES:
            category = "Food & Dining" if raw.get("type") == "expense" else "Freelance / Income"

        amount_dec = max(Decimal("0.00"), q_money(raw.get("amount") or "0.00"))
        occurred_on: date = raw["occurred_on"]
        created_at: datetime | None = raw.get("created_at")

        ordinary.append(
            {
                "id": str(tx_id),
                "account_id": str(raw.get("account_id") or ""),
                "title": title,
                "normalized_description": normalize_description(title),
                "category": category,
                "type": str(raw.get("type") or "expense"),
                "status": str(raw.get("status") or "completed"),
                "amount_decimal": amount_dec,
                "amount": float(amount_dec),
                "occurred_on": occurred_on,
                "occurred_ts": pd.Timestamp(occurred_on),
                "year_month": f"{occurred_on.year:04d}-{occurred_on.month:02d}",
                "is_anomaly": bool(raw.get("is_anomaly", False)),
                "anomaly_score": float(raw["anomaly_score"]) if raw.get("anomaly_score") is not None else None,
                "anomaly_reason": raw.get("anomaly_reason"),
                "created_at": created_at.isoformat() if isinstance(created_at, datetime) else occurred_on.isoformat(),
            }
        )

    # Sort strictly chronologically to prevent future leakage in rolling features & splits.
    ordinary.sort(key=lambda r: (r["occurred_on"], r["created_at"], r["id"]))

    if ordinary:
        full_df = pd.DataFrame(ordinary)
        expense_df = full_df[full_df["type"] == "expense"].reset_index(drop=True)
    else:
        empty_cols = [
            "id",
            "account_id",
            "title",
            "normalized_description",
            "category",
            "type",
            "status",
            "amount_decimal",
            "amount",
            "occurred_on",
            "occurred_ts",
            "year_month",
            "is_anomaly",
            "anomaly_score",
            "anomaly_reason",
            "created_at",
        ]
        full_df = pd.DataFrame(columns=empty_cols)
        expense_df = pd.DataFrame(columns=empty_cols)

    # Monthly cashflow aggregation (chronological continuous months where transactions exist).
    if ordinary:
        min_date = ordinary[0]["occurred_on"].replace(day=1)
        max_date = max(ordinary[-1]["occurred_on"], date.today()).replace(day=1)
        months: list[str] = []
        cursor = min_date
        while cursor <= max_date:
            months.append(f"{cursor.year:04d}-{cursor.month:02d}")
            cursor = (
                date(cursor.year + 1, 1, 1)
                if cursor.month == 12
                else date(cursor.year, cursor.month + 1, 1)
            )

        grouped_inc: dict[str, Decimal] = {m: Decimal("0.00") for m in months}
        grouped_exp: dict[str, Decimal] = {m: Decimal("0.00") for m in months}
        grouped_cnt: dict[str, int] = {m: 0 for m in months}
        for row in ordinary:
            ym = row["year_month"]
            if ym not in grouped_inc:
                continue
            if row["type"] == "income":
                grouped_inc[ym] = q_money(grouped_inc[ym] + row["amount_decimal"])
            else:
                grouped_exp[ym] = q_money(grouped_exp[ym] + row["amount_decimal"])
                grouped_cnt[ym] += 1

        monthly_rows = []
        for idx, ym in enumerate(months):
            yr, mo = (int(p) for p in ym.split("-"))
            inc = grouped_inc[ym]
            exp = grouped_exp[ym]
            monthly_rows.append(
                {
                    "month_index": idx,
                    "year_month": ym,
                    "month_num": mo,
                    "month_label": date(yr, mo, 1).strftime("%b %Y"),
                    "income_decimal": inc,
                    "expense_decimal": exp,
                    "savings_decimal": q_money(inc - exp),
                    "income": float(inc),
                    "expense": float(exp),
                    "savings": float(q_money(inc - exp)),
                    "expense_count": grouped_cnt[ym],
                }
            )
        monthly_df = pd.DataFrame(monthly_rows)
    else:
        monthly_df = pd.DataFrame(
            columns=[
                "month_index",
                "year_month",
                "month_num",
                "month_label",
                "income_decimal",
                "expense_decimal",
                "savings_decimal",
                "income",
                "expense",
                "savings",
                "expense_count",
            ]
        )

    total_balance = q_money(
        sum((q_money(a.get("current_balance") or "0.00") for a in accounts), Decimal("0.00"))
    )

    if len(monthly_df) > 0:
        last_row = monthly_df.iloc[-1]
        latest_inc = last_row["income_decimal"]
        latest_exp = last_row["expense_decimal"]
    else:
        latest_inc = Decimal("0.00")
        latest_exp = Decimal("0.00")

    fingerprint_material = {
        "user_id": str(user_id),
        "accounts": [
            (str(a["id"]), str(q_money(a.get("current_balance") or "0.00")))
            for a in sorted(accounts, key=lambda x: str(x["id"]))
        ],
        "tx": [
            (r["id"], str(r["amount_decimal"]), r["occurred_on"].isoformat(), r["category"], r["type"])
            for r in ordinary
        ],
        "goals": [
            (str(g["id"]), str(q_money(g.get("current_amount") or "0.00")), str(q_money(g.get("target_amount") or "0.00")))
            for g in sorted(goals, key=lambda x: str(x["id"]))
        ],
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_material, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()

    return PreprocessedUserDataset(
        user_id=user_id,
        data_fingerprint=fingerprint,
        accounts=accounts,
        goals=goals,
        contributions=contributions,
        ordinary_records=ordinary,
        full_df=full_df,
        expense_df=expense_df,
        monthly_df=monthly_df,
        total_balance=total_balance,
        latest_month_income=latest_inc,
        latest_month_expenses=latest_exp,
    )


async def load_user_preprocessed_dataset(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> PreprocessedUserDataset:
    """Query strictly user-owned PostgreSQL rows and build PreprocessedUserDataset."""
    accounts_orm = (
        await db.scalars(
            select(FinancialAccount)
            .where(FinancialAccount.user_id == user_id)
            .order_by(FinancialAccount.created_at.asc())
        )
    ).all()

    txs_orm = (
        await db.scalars(
            select(Transaction)
            .where(Transaction.user_id == user_id)
            .order_by(Transaction.occurred_on.asc(), Transaction.created_at.asc())
        )
    ).all()

    goals_orm = (
        await db.scalars(
            select(SavingsGoal)
            .where(SavingsGoal.user_id == user_id)
            .order_by(SavingsGoal.deadline.asc())
        )
    ).all()

    contribs_orm = (
        await db.scalars(
            select(GoalContribution)
            .where(GoalContribution.user_id == user_id)
            .order_by(GoalContribution.contributed_at.asc())
        )
    ).all()

    goal_tx_ids = {c.transaction_id for c in contribs_orm if c.transaction_id is not None}

    accounts = [
        {
            "id": acc.id,
            "name": acc.name,
            "account_type": acc.account_type,
            "currency": acc.currency,
            "current_balance": acc.current_balance,
        }
        for acc in accounts_orm
    ]
    transactions = [
        {
            "id": tx.id,
            "account_id": tx.account_id,
            "title": tx.title,
            "category": tx.category,
            "amount": tx.amount,
            "type": tx.type,
            "status": tx.status,
            "occurred_on": tx.occurred_on,
            "is_anomaly": tx.is_anomaly,
            "anomaly_score": tx.anomaly_score,
            "anomaly_reason": tx.anomaly_reason,
            "created_at": tx.created_at,
        }
        for tx in txs_orm
    ]
    goals = [
        {
            "id": g.id,
            "name": g.name,
            "target_amount": g.target_amount,
            "current_amount": g.current_amount,
            "deadline": g.deadline,
            "category": g.category,
            "monthly_contribution_target": g.monthly_contribution_target,
        }
        for g in goals_orm
    ]
    contributions = [
        {
            "id": c.id,
            "goal_id": c.goal_id,
            "transaction_id": c.transaction_id,
            "amount": c.amount,
            "contributed_at": c.contributed_at,
        }
        for c in contribs_orm
    ]

    return build_preprocessed_dataset(
        user_id=user_id,
        accounts=accounts,
        transactions=transactions,
        goals=goals,
        contributions=contributions,
        goal_linked_tx_ids=goal_tx_ids,
    )
