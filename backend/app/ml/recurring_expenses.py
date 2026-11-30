"""Advisory recurring expense & subscription interval detector."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import numpy as np

from app.ml.preprocessing import PreprocessedUserDataset, q_money
from app.schemas.analytics import RecurringExpenseItem, RecurringExpensesResponse

_FREQUENCY_WINDOWS: list[tuple[str, float, float, Decimal]] = [
    ("weekly", 5.0, 9.0, Decimal("4.33")),
    ("biweekly", 12.0, 17.0, Decimal("2.17")),
    ("monthly", 25.0, 35.0, Decimal("1.00")),
    ("quarterly", 82.0, 100.0, Decimal("0.33")),
]


def detect_recurring_expenses(
    dataset: PreprocessedUserDataset,
) -> RecurringExpensesResponse:
    """Detect recurring bills and subscriptions using normalized descriptions, amounts, and intervals."""
    df = dataset.expense_df
    if df.empty:
        return RecurringExpensesResponse(
            items=[],
            estimated_monthly_commitments=Decimal("0.00"),
            detection_method="interval_and_amount_consistency",
            disclaimer="No ordinary expense transactions found for recurring payment analysis.",
        )

    detected: list[RecurringExpenseItem] = []
    monthly_total = Decimal("0.00")

    for (norm_desc, category), group in df.groupby(["normalized_description", "category"]):
        if len(group) < 2:
            continue

        ordered = group.sort_values("occurred_on")
        dates = ordered["occurred_on"].tolist()
        amounts = ordered["amount"].astype(float).tolist()

        intervals = [
            float((dates[i] - dates[i - 1]).days)
            for i in range(1, len(dates))
            if (dates[i] - dates[i - 1]).days > 0
        ]
        if not intervals:
            continue

        avg_interval = float(np.mean(intervals))
        matched_freq: str | None = None
        monthly_multiplier = Decimal("1.00")
        for freq_name, low_d, high_d, mult in _FREQUENCY_WINDOWS:
            if low_d <= avg_interval <= high_d:
                matched_freq = freq_name
                monthly_multiplier = mult
                break

        if matched_freq is None:
            continue

        mean_amt = float(np.mean(amounts))
        std_amt = float(np.std(amounts)) if len(amounts) > 1 else 0.0
        cv_amt = std_amt / mean_amt if mean_amt > 1e-6 else 1.0
        if cv_amt > 0.25:
            continue

        interval_std = float(np.std(intervals)) if len(intervals) > 1 else 0.0
        interval_cv = interval_std / max(1.0, avg_interval)
        if len(intervals) >= 2 and interval_cv > 0.30:
            continue

        count_score = min(1.0, len(amounts) / 4.0) * 0.35
        amount_stability = max(0.0, 1.0 - cv_amt * 2.5) * 0.40
        cadence_stability = max(0.0, 1.0 - interval_cv * 2.0) * 0.25
        confidence = round(min(0.99, max(0.35, count_score + amount_stability + cadence_stability)), 2)

        recurring_amt = q_money(mean_amt)
        last_paid = dates[-1]
        next_date = last_paid + timedelta(days=max(1, int(round(avg_interval))))
        monthly_total = q_money(monthly_total + (recurring_amt * monthly_multiplier))

        detected.append(
            RecurringExpenseItem(
                normalized_description=str(norm_desc),
                category=str(category),
                recurring_amount=recurring_amt,
                frequency=matched_freq,  # type: ignore[arg-type]
                average_interval_days=round(avg_interval, 1),
                occurrence_count=int(len(amounts)),
                last_paid_on=last_paid,
                estimated_next_payment_date=next_date,
                confidence=confidence,
            )
        )

    detected.sort(key=lambda item: (item.confidence, item.recurring_amount), reverse=True)
    return RecurringExpensesResponse(
        items=detected,
        estimated_monthly_commitments=monthly_total,
        detection_method="interval_and_amount_consistency",
        disclaimer=(
            "Recurring payments are detected strictly in read-only mode for planning awareness. "
            "FinPilot AI never cancels subscriptions or modifies bills automatically."
        ),
    )
