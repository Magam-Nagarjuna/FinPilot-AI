"""Deterministic synthetic unit and evaluation tests for Phase 10 ML modules."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.config import settings
from app.ml.anomaly_detection import detect_anomalies, train_isolation_forest
from app.ml.expense_forecasting import forecast_expenses
from app.ml.financial_health import compute_financial_health_score, project_savings_goals
from app.ml.model_manager import MLModelManager
from app.ml.preprocessing import build_preprocessed_dataset, normalize_description
from app.ml.recurring_expenses import detect_recurring_expenses
from app.ml.spending_analysis import analyze_spending_patterns, recommend_budgets


def _make_synthetic_dataset(
    *,
    months: int = 8,
    include_spike: bool = True,
    include_goal_transfer: bool = True,
):
    user_id = uuid.uuid4()
    acc_id = uuid.uuid4()
    goal_id = uuid.uuid4()
    today = date.today().replace(day=1)

    txs: list[dict] = []
    goal_tx_ids: set[uuid.UUID] = set()
    contribs: list[dict] = []

    # Build deterministic historical months chronologically
    for m_back in range(months - 1, -1, -1):
        # Compute year/month cleanly going backward from today
        tot_m = (today.year * 12 + (today.month - 1)) - m_back
        yr, mo = tot_m // 12, (tot_m % 12) + 1
        m_start = date(yr, mo, 1)

        # Monthly salary income
        txs.append(
            {
                "id": uuid.uuid4(),
                "account_id": acc_id,
                "title": "Tech Corp Payroll",
                "category": "Freelance / Income",
                "amount": Decimal("85000.00"),
                "type": "income",
                "status": "completed",
                "occurred_on": m_start + timedelta(days=1),
                "is_anomaly": False,
                "anomaly_score": None,
                "anomaly_reason": None,
                "created_at": datetime.now(UTC),
            }
        )

        # Recurring rent on day 3
        txs.append(
            {
                "id": uuid.uuid4(),
                "account_id": acc_id,
                "title": "Metro Apartment Rent #102",
                "category": "Housing & Rent",
                "amount": Decimal("22000.00"),
                "type": "expense",
                "status": "completed",
                "occurred_on": m_start + timedelta(days=2),
                "is_anomaly": False,
                "anomaly_score": None,
                "anomaly_reason": None,
                "created_at": datetime.now(UTC),
            }
        )

        # Recurring fiber internet on day 10
        txs.append(
            {
                "id": uuid.uuid4(),
                "account_id": acc_id,
                "title": "Airtel Fiber Broadband #9912",
                "category": "Utilities",
                "amount": Decimal("999.00"),
                "type": "expense",
                "status": "completed",
                "occurred_on": m_start + timedelta(days=9),
                "is_anomaly": False,
                "anomaly_score": None,
                "anomaly_reason": None,
                "created_at": datetime.now(UTC),
            }
        )

        # Recurring streaming subscription on day 14
        txs.append(
            {
                "id": uuid.uuid4(),
                "account_id": acc_id,
                "title": "Netflix Subscription",
                "category": "Entertainment",
                "amount": Decimal("649.00"),
                "type": "expense",
                "status": "completed",
                "occurred_on": m_start + timedelta(days=13),
                "is_anomaly": False,
                "anomaly_score": None,
                "anomaly_reason": None,
                "created_at": datetime.now(UTC),
            }
        )

        # Frequent regular dining & transport items (6 per month -> >= 48 across 8 months)
        for idx, offset in enumerate([4, 7, 12, 17, 21, 25]):
            txs.append(
                {
                    "id": uuid.uuid4(),
                    "account_id": acc_id,
                    "title": f"Daily Cafe & Meals #{idx}",
                    "category": "Food & Dining",
                    "amount": Decimal("450.00") + Decimal(idx * 35),
                    "type": "expense",
                    "status": "completed",
                    "occurred_on": m_start + timedelta(days=min(27, offset)),
                    "is_anomaly": False,
                    "anomaly_score": None,
                    "anomaly_reason": None,
                    "created_at": datetime.now(UTC),
                }
            )

        # Regular transport & groceries
        txs.append(
            {
                "id": uuid.uuid4(),
                "account_id": acc_id,
                "title": "Metro Transit Pass",
                "category": "Transport",
                "amount": Decimal("1800.00"),
                "type": "expense",
                "status": "completed",
                "occurred_on": m_start + timedelta(days=5),
                "is_anomaly": False,
                "anomaly_score": None,
                "anomaly_reason": None,
                "created_at": datetime.now(UTC),
            }
        )

    spike_tx_id = uuid.uuid4()
    if include_spike:
        txs.append(
            {
                "id": spike_tx_id,
                "account_id": acc_id,
                "title": "Unusual Luxury Electronics Purchase",
                "category": "Shopping",
                "amount": Decimal("48000.00"),
                "type": "expense",
                "status": "completed",
                "occurred_on": today + timedelta(days=2),
                "is_anomaly": False,
                "anomaly_score": None,
                "anomaly_reason": None,
                "created_at": datetime.now(UTC),
            }
        )

    goal_transfer_id = uuid.uuid4()
    if include_goal_transfer:
        txs.append(
            {
                "id": goal_transfer_id,
                "account_id": acc_id,
                "title": "Goal Deposit: Emergency Cushion",
                "category": "Investments",
                "amount": Decimal("15000.00"),
                "type": "expense",
                "status": "completed",
                "occurred_on": today + timedelta(days=1),
                "is_anomaly": False,
                "anomaly_score": None,
                "anomaly_reason": None,
                "created_at": datetime.now(UTC),
            }
        )
        goal_tx_ids.add(goal_transfer_id)
        contribs.append(
            {
                "id": uuid.uuid4(),
                "goal_id": goal_id,
                "transaction_id": goal_transfer_id,
                "amount": Decimal("15000.00"),
                "contributed_at": datetime.now(UTC),
            }
        )

    accounts = [
        {
            "id": acc_id,
            "name": "Primary Bank",
            "account_type": "bank",
            "currency": "INR",
            "current_balance": Decimal("120000.00"),
        }
    ]
    goals = [
        {
            "id": goal_id,
            "name": "Emergency Cushion",
            "target_amount": Decimal("180000.00"),
            "current_amount": Decimal("60000.00"),
            "deadline": date.today() + timedelta(days=180),
            "category": "Emergency Reserve",
            "monthly_contribution_target": Decimal("15000.00"),
        }
    ]

    ds = build_preprocessed_dataset(
        user_id=user_id,
        accounts=accounts,
        transactions=txs,
        goals=goals,
        contributions=contribs,
        goal_linked_tx_ids=goal_tx_ids,
    )
    return ds, spike_tx_id, goal_transfer_id


def test_preprocessing_excludes_internal_goal_transfers_and_normalizes_text() -> None:
    ds, spike_id, transfer_id = _make_synthetic_dataset(months=8)
    ids_present = set(ds.full_df["id"].tolist())
    assert str(spike_id) in ids_present
    assert str(transfer_id) not in ids_present
    assert normalize_description("Airtel Fiber Broadband #9912") == "airtel fiber broadband"
    assert isinstance(ds.total_balance, Decimal)


def test_isolation_forest_anomaly_detection_and_rule_fallback() -> None:
    ds_rich, spike_id, _ = _make_synthetic_dataset(months=8, include_spike=True)
    assert len(ds_rich.expense_df) >= settings.ML_MIN_TRAINING_TRANSACTIONS

    artifact = train_isolation_forest(ds_rich, model_version="test-iforest-v1")
    assert artifact is not None
    res = detect_anomalies(ds_rich, artifact=artifact)
    assert res.detection_method == "isolation_forest"
    assert res.sufficient_data is True
    assert any(item.transaction_id == spike_id for item in res.anomalies)
    assert all(item.is_fraud_confirmed is False for item in res.anomalies)

    # Small history (< ML_MIN_TRAINING_TRANSACTIONS) falls back cleanly to rule-based
    ds_small, small_spike_id, _ = _make_synthetic_dataset(months=2, include_spike=True)
    assert len(ds_small.expense_df) < settings.ML_MIN_TRAINING_TRANSACTIONS
    fallback_res = detect_anomalies(ds_small)
    assert fallback_res.detection_method == "rule_based_fallback"
    assert fallback_res.sufficient_data is False
    assert any(item.transaction_id == small_spike_id for item in fallback_res.anomalies)


def test_expense_forecasting_evaluation_and_short_history_fallback() -> None:
    ds_long, _, _ = _make_synthetic_dataset(months=8, include_spike=False)
    fc = forecast_expenses(ds_long, horizon_months=3)
    assert fc.method == "linear_regression_with_seasonal_baseline"
    assert fc.sufficient_data is True
    assert len(fc.monthly_points) == 3
    assert fc.evaluation is not None
    assert fc.evaluation.test_months_evaluated >= 1
    assert fc.evaluation.mae >= Decimal("0.00")
    assert fc.evaluation.rmse >= Decimal("0.00")
    assert fc.next_month_expense > Decimal("0.00")
    assert len(fc.category_forecasts) >= 3

    ds_short, _, _ = _make_synthetic_dataset(months=2, include_spike=False)
    fc_short = forecast_expenses(ds_short, horizon_months=3)
    assert fc_short.method == "statistical_average_fallback"
    assert fc_short.sufficient_data is False
    assert fc_short.evaluation is None
    assert all(pt.lower_bound is None and pt.upper_bound is None for pt in fc_short.monthly_points)


def test_recurring_detection_clustering_budgets_goals_and_health_score() -> None:
    ds, _, _ = _make_synthetic_dataset(months=8, include_spike=True)
    recurring = detect_recurring_expenses(ds)
    descs = {item.normalized_description for item in recurring.items}
    assert "airtel fiber broadband" in descs or "netflix subscription" in descs
    assert recurring.estimated_monthly_commitments > Decimal("0.00")

    patterns = analyze_spending_patterns(ds, recurring=recurring)
    assert patterns.method == "kmeans_clustering"
    assert patterns.sufficient_data is True
    assert patterns.cluster_count >= 2
    assert patterns.silhouette_score is not None

    fc = forecast_expenses(ds)
    budgets = recommend_budgets(ds, forecast=fc, recurring=recurring)
    assert budgets.total_recommended_budget > Decimal("0.00")
    # Ensure no duplicate categories in budget recommendations (prevents double counting)
    budget_cats = [r.category for r in budgets.recommendations]
    assert len(budget_cats) == len(set(budget_cats))

    goal_proj = project_savings_goals(ds, forecast=fc)
    assert len(goal_proj.projections) == 1
    proj = goal_proj.projections[0]
    assert proj.required_monthly_contribution > Decimal("0.00")
    assert len(proj.scenarios) == 3

    health = compute_financial_health_score(ds, budgets=budgets, goals_proj=goal_proj)
    assert 0 <= health.overall_score <= 100
    assert sum(f.weight_percent for f in health.factors) == 100
    assert "NOT an official credit score" in health.disclaimer


def test_empty_dataset_and_hmac_tamper_rejection(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty_ds = build_preprocessed_dataset(
        user_id=uuid.uuid4(),
        accounts=[],
        transactions=[],
        goals=[],
        contributions=[],
        goal_linked_tx_ids=set(),
    )
    assert detect_anomalies(empty_ds).detection_method == "insufficient_data"
    assert forecast_expenses(empty_ds).method == "insufficient_data"
    assert detect_recurring_expenses(empty_ds).items == []
    assert analyze_spending_patterns(empty_ds).method == "insufficient_data"

    empty_fc = forecast_expenses(empty_ds)
    empty_rec = detect_recurring_expenses(empty_ds)
    empty_budgets = recommend_budgets(empty_ds, forecast=empty_fc, recurring=empty_rec)
    empty_goals = project_savings_goals(empty_ds, forecast=empty_fc)
    empty_health = compute_financial_health_score(empty_ds, budgets=empty_budgets, goals_proj=empty_goals)
    assert empty_health.overall_score == 0
    assert empty_health.status_label == "Insufficient Data"

    # Test HMAC tamper rejection on cached .joblib model artifacts
    monkeypatch.setattr(settings, "ML_ARTIFACT_DIR", str(tmp_path))
    ds, _, _ = _make_synthetic_dataset(months=8, include_spike=True)
    mgr = MLModelManager()
    artifact = train_isolation_forest(ds, model_version="tamper-test-v1")
    assert artifact is not None
    mgr._save_verified_artifact(
        ds.user_id,
        "isolation_forest",
        artifact,
        {
            "user_id": str(ds.user_id),
            "data_fingerprint": ds.data_fingerprint,
            "trained_at": datetime.now(UTC).isoformat(),
        },
    )
    loaded_ok, _ = mgr._load_verified_artifact(ds.user_id, "isolation_forest", ds.data_fingerprint)
    assert loaded_ok is not None

    # Corrupt .joblib bytes -> signature check rejects deserialization
    model_file = tmp_path / f"user_{ds.user_id}" / "isolation_forest.joblib"
    model_file.write_bytes(b"untrusted-tampered-bytes")
    loaded_tampered, _ = mgr._load_verified_artifact(ds.user_id, "isolation_forest", ds.data_fingerprint)
    assert loaded_tampered is None
