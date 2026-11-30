"""Scikit-learn Isolation Forest anomaly detection with deterministic rule fallback."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.ml.feature_engineering import engineer_expense_features
from app.ml.preprocessing import PreprocessedUserDataset, q_money
from app.schemas.analytics import AnomalyDetectionResponse, AnomalyPredictionItem
from app.services.alert_service import create_alert_if_unique


@dataclass
class TrainedAnomalyArtifact:
    """Serializable per-user Isolation Forest pipeline artifact."""

    scaler: StandardScaler
    model: IsolationForest
    model_version: str
    sample_count: int
    score_min: float
    score_max: float


def train_isolation_forest(
    dataset: PreprocessedUserDataset,
    *,
    model_version: str,
    contamination: float | None = None,
) -> TrainedAnomalyArtifact | None:
    """Train per-user StandardScaler + IsolationForest on engineered expense features."""
    min_tx = max(10, int(settings.ML_MIN_TRAINING_TRANSACTIONS))
    if not settings.ML_ENABLED or len(dataset.expense_df) < min_tx:
        return None

    matrix, _, _ = engineer_expense_features(dataset)
    if matrix.shape[0] < min_tx:
        return None

    scaler = StandardScaler()
    scaled = scaler.fit_transform(matrix)

    contam = float(contamination if contamination is not None else settings.ML_ANOMALY_CONTAMINATION)
    contam = min(0.25, max(0.01, contam))

    model = IsolationForest(
        n_estimators=100,
        contamination=contam,
        random_state=42,
        n_jobs=1,
    )
    model.fit(scaled)
    raw_scores = -model.decision_function(scaled)

    return TrainedAnomalyArtifact(
        scaler=scaler,
        model=model,
        model_version=model_version,
        sample_count=int(matrix.shape[0]),
        score_min=float(np.min(raw_scores)),
        score_max=float(np.max(raw_scores)),
    )


def _severity_from_score(score: float) -> str:
    if score >= 0.80:
        return "high"
    if score >= 0.60:
        return "medium"
    return "low"


def _explain_ml_outlier(row: Any) -> str:
    reasons: list[str] = []
    ratio = float(row.get("feat_ratio_cat_median", 1.0))
    z_g = float(row.get("feat_z_global", 0.0))
    cnt_7d = float(row.get("feat_rolling_7d_count", 0.0))
    cat_30d = float(row.get("feat_cat_freq_30d", 0.0))

    if ratio >= 2.0:
        reasons.append(f"{ratio:.1f}x higher than your typical {row['category']} spend")
    elif z_g >= 1.75:
        reasons.append("Unusually large transaction compared to your overall spending")

    if cnt_7d >= 5.0:
        reasons.append("High recent spending frequency over 7 days")
    if cat_30d >= 6.0 and ratio >= 1.5:
        reasons.append(f"Elevated {row['category']} activity spike")

    if not reasons:
        reasons.append("Pattern deviates from your historical spending distribution")
    return "; ".join(reasons)


def detect_anomalies(
    dataset: PreprocessedUserDataset,
    *,
    artifact: TrainedAnomalyArtifact | None = None,
    model_version: str = "iforest-v1",
) -> AnomalyDetectionResponse:
    """Predict spending anomalies via Isolation Forest or rule-based fallback."""
    min_tx = max(10, int(settings.ML_MIN_TRAINING_TRANSACTIONS))
    expense_df = dataset.expense_df
    total_count = int(len(expense_df))

    if total_count == 0:
        return AnomalyDetectionResponse(
            detection_method="insufficient_data",
            model_version="none",
            sufficient_data=False,
            minimum_transactions_required=min_tx,
            analyzed_transaction_count=0,
            anomalies=[],
            disclaimer=(
                "No ordinary expense transactions found yet. "
                "Anomaly flags are advisory only and never indicate confirmed fraud."
            ),
        )

    if settings.ML_ENABLED and total_count >= min_tx:
        active_artifact = artifact or train_isolation_forest(dataset, model_version=model_version)
        if active_artifact is not None:
            matrix, _, feat_df = engineer_expense_features(dataset)
            scaled = active_artifact.scaler.transform(matrix)
            preds = active_artifact.model.predict(scaled)
            raw_scores = -active_artifact.model.decision_function(scaled)

            span = max(1e-6, active_artifact.score_max - active_artifact.score_min)
            norm_scores = np.clip((raw_scores - active_artifact.score_min) / span, 0.0, 1.0)

            items: list[AnomalyPredictionItem] = []
            for idx, pred in enumerate(preds):
                score = float(norm_scores[idx])
                row = feat_df.iloc[idx]
                if pred == -1 or score >= 0.72:
                    items.append(
                        AnomalyPredictionItem(
                            transaction_id=uuid.UUID(str(row["id"])),
                            title=str(row["title"]),
                            category=str(row["category"]),
                            amount=q_money(row["amount_decimal"]),
                            occurred_on=row["occurred_on"],
                            anomaly_score=round(score, 3),
                            severity=_severity_from_score(score),  # type: ignore[arg-type]
                            explanation=_explain_ml_outlier(row),
                            detection_method="isolation_forest",
                            is_fraud_confirmed=False,
                        )
                    )

            items.sort(key=lambda x: x.anomaly_score, reverse=True)
            return AnomalyDetectionResponse(
                detection_method="isolation_forest",
                model_version=active_artifact.model_version,
                sufficient_data=True,
                minimum_transactions_required=min_tx,
                analyzed_transaction_count=total_count,
                anomalies=items[:20],
                disclaimer=(
                    "Detected using per-user Scikit-learn Isolation Forest over engineered "
                    "transaction features. Unusual transactions require user verification and "
                    "are not confirmed fraud."
                ),
            )

    # Rule-based fallback aligned with transaction_service._evaluate_rule_anomaly.
    _, _, feat_df = engineer_expense_features(dataset)
    fallback_items: list[AnomalyPredictionItem] = []
    for idx in range(len(feat_df)):
        row = feat_df.iloc[idx]
        amt = float(row["amount"])
        cat = str(row["category"])
        ratio = float(row.get("feat_ratio_cat_median", 1.0))

        rule_score: float | None = None
        rule_reason: str | None = None

        if bool(row.get("is_anomaly")) and row.get("anomaly_reason"):
            rule_score = float(row["anomaly_score"] or 0.78)
            rule_reason = str(row["anomaly_reason"])
        elif cat == "Food & Dining" and amt > 1200.0:
            rule_score = 0.85
            rule_reason = "High single dining expenditure (> ₹1,200)"
        elif cat == "Shopping" and amt > 4000.0:
            rule_score = 0.80
            rule_reason = "Significant shopping expenditure flagged for review"
        elif idx >= 3 and ratio >= 2.5:
            rule_score = 0.76
            rule_reason = f"Exceeds 2.5x your typical {cat} expense"

        if rule_score is not None and rule_reason is not None:
            fallback_items.append(
                AnomalyPredictionItem(
                    transaction_id=uuid.UUID(str(row["id"])),
                    title=str(row["title"]),
                    category=cat,
                    amount=q_money(row["amount_decimal"]),
                    occurred_on=row["occurred_on"],
                    anomaly_score=round(rule_score, 3),
                    severity=_severity_from_score(rule_score),  # type: ignore[arg-type]
                    explanation=rule_reason,
                    detection_method="rule_based_fallback",
                    is_fraud_confirmed=False,
                )
            )

    fallback_items.sort(key=lambda x: x.anomaly_score, reverse=True)
    return AnomalyDetectionResponse(
        detection_method="rule_based_fallback",
        model_version="rules-fallback-v1",
        sufficient_data=False,
        minimum_transactions_required=min_tx,
        analyzed_transaction_count=total_count,
        anomalies=fallback_items[:20],
        disclaimer=(
            f"Fewer than {min_tx} expense transactions available ({total_count} found); "
            "using deterministic rule-based outlier detection instead of Isolation Forest. "
            "Flagged items are advisory only and never confirmed fraud."
        ),
    )


async def sync_anomaly_smart_alerts(
    db: AsyncSession,
    user_id: uuid.UUID,
    response: AnomalyDetectionResponse,
) -> int:
    """Create Smart Alerts for newly detected ML anomalies without duplicating existing alerts."""
    created_count = 0
    for item in response.anomalies[:5]:
        if item.severity not in {"medium", "high"}:
            continue
        alert = await create_alert_if_unique(
            db,
            user_id=user_id,
            title=f"Unusual Transaction: {item.title}",
            message=(
                f"Flagged ₹{item.amount:,.2f} in {item.category} ({item.detection_method}). "
                f"Reason: {item.explanation}. Please verify if expected."
            ),
            alert_type="alert",
            dedupe_unread_only=False,
        )
        if alert is not None:
            created_count += 1
    if created_count > 0:
        await db.commit()
    return created_count
