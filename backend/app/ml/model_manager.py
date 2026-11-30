"""Per-user ML model caching, HMAC integrity verification, invalidation, and thread offload."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import uuid
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import joblib
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

from app.core.config import BACKEND_DIR, settings
from app.ml.anomaly_detection import (
    TrainedAnomalyArtifact,
    detect_anomalies,
    sync_anomaly_smart_alerts,
    train_isolation_forest,
)
from app.ml.expense_forecasting import forecast_expenses
from app.ml.financial_health import compute_financial_health_score, project_savings_goals
from app.ml.preprocessing import PreprocessedUserDataset, load_user_preprocessed_dataset
from app.ml.recurring_expenses import detect_recurring_expenses
from app.ml.spending_analysis import analyze_spending_patterns, recommend_budgets
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    AnomalyDetectionResponse,
    BudgetRecommendationsResponse,
    ExpenseForecastResponse,
    FinancialHealthResponse,
    GoalProjectionsResponse,
    ModelArtifactMetadata,
    RecurringExpensesResponse,
    RetrainAnalyticsResponse,
    SpendingPatternsResponse,
)
from app.services.alert_service import create_alert_if_unique


def _artifact_root() -> Path:
    configured = (settings.ML_ARTIFACT_DIR or "").strip()
    if configured:
        return Path(configured).resolve()
    return (BACKEND_DIR / ".ml_cache").resolve()


def _hmac_key() -> bytes:
    return hashlib.sha256(
        f"finpilot-ml:{settings.JWT_SECRET_KEY}".encode("utf-8")
    ).digest()


def _sign_bytes(payload: bytes) -> str:
    return hmac.new(_hmac_key(), payload, hashlib.sha256).hexdigest()


class MLModelManager:
    """Thread-safe, user-isolated ML model trainer, HMAC-verified cache, and analytics orchestrator."""

    def __init__(self) -> None:
        self._user_locks: dict[str, asyncio.Lock] = {}
        self._memory_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._invalidated_users: set[str] = set()

    @property
    def _max_cached_users(self) -> int:
        return max(4, int(settings.ML_MEMORY_CACHE_MAX_USERS))

    def _lock_for_user(self, user_id: uuid.UUID) -> asyncio.Lock:
        key = str(user_id)
        lock = self._user_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._user_locks[key] = lock
        return lock

    def invalidate_user_models(self, user_id: uuid.UUID) -> None:
        """Mark cached models stale immediately after user transactions/accounts/goals mutate."""
        key = str(user_id)
        self._invalidated_users.add(key)
        self._memory_cache.pop(key, None)

        user_dir = _artifact_root() / f"user_{key}"
        if user_dir.exists():
            for file_path in user_dir.glob("*"):
                try:
                    file_path.unlink()
                except OSError:
                    pass

    def _save_verified_artifact(
        self,
        user_id: uuid.UUID,
        name: str,
        artifact: object,
        meta: dict[str, Any],
    ) -> None:
        try:
            user_dir = _artifact_root() / f"user_{user_id}"
            user_dir.mkdir(parents=True, exist_ok=True)
            model_path = user_dir / f"{name}.joblib"
            sig_path = user_dir / f"{name}.sig"
            meta_path = user_dir / f"{name}.meta.json"

            joblib.dump(artifact, model_path, compress=3)
            raw_bytes = model_path.read_bytes()
            sig_path.write_text(_sign_bytes(raw_bytes), encoding="utf-8")
            meta_path.write_text(json.dumps(meta, separators=(",", ":")), encoding="utf-8")
        except OSError as exc:
            logger.warning(
                "ml_artifact_save_skipped artifact=%s exc_type=%s",
                name,
                type(exc).__name__,
            )

    def _load_verified_artifact(
        self,
        user_id: uuid.UUID,
        name: str,
        expected_fingerprint: str,
    ) -> tuple[Any | None, dict[str, Any] | None]:
        """Verify HMAC signature and data fingerprint before deserializing any joblib file."""
        user_dir = _artifact_root() / f"user_{user_id}"
        model_path = user_dir / f"{name}.joblib"
        sig_path = user_dir / f"{name}.sig"
        meta_path = user_dir / f"{name}.meta.json"

        if not (model_path.exists() and sig_path.exists() and meta_path.exists()):
            return None, None

        try:
            raw_bytes = model_path.read_bytes()
            stored_sig = sig_path.read_text(encoding="utf-8").strip()
            expected_sig = _sign_bytes(raw_bytes)
            if not hmac.compare_digest(stored_sig, expected_sig):
                logger.warning("ml_artifact_hmac_mismatch artifact=%s", name)
                return None, None

            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("user_id") != str(user_id):
                logger.warning("ml_artifact_owner_mismatch artifact=%s", name)
                return None, None
            if meta.get("data_fingerprint") != expected_fingerprint:
                return None, None

            trained_at_str = meta.get("trained_at")
            if trained_at_str:
                trained_at = datetime.fromisoformat(trained_at_str)
                max_age = timedelta(hours=max(1, int(settings.ML_RETRAIN_INTERVAL_HOURS)))
                if datetime.now(UTC) - trained_at > max_age:
                    return None, None

            loaded = joblib.load(model_path)
            return loaded, meta
        except Exception as exc:
            logger.warning("ml_artifact_load_failed artifact=%s exc_type=%s", name, type(exc).__name__)
            return None, None

    def _compute_analytics_sync(
        self,
        dataset: PreprocessedUserDataset,
        *,
        force_retrain: bool = False,
    ) -> AnalyticsOverviewResponse:
        user_key = str(dataset.user_id)
        was_invalidated = user_key in self._invalidated_users

        if not force_retrain and not was_invalidated:
            mem_entry = self._memory_cache.get(user_key)
            if mem_entry and mem_entry.get("fingerprint") == dataset.data_fingerprint:
                cached_at: datetime = mem_entry["cached_at"]
                max_age = timedelta(hours=max(1, int(settings.ML_RETRAIN_INTERVAL_HOURS)))
                if datetime.now(UTC) - cached_at <= max_age:
                    self._memory_cache.move_to_end(user_key)
                    return mem_entry["overview"]

        # Load or train Isolation Forest artifact safely with HMAC verification.
        iforest_artifact: TrainedAnomalyArtifact | None = None
        iforest_cache_hit = False
        iforest_trained_at: datetime | None = None

        if not force_retrain and not was_invalidated:
            loaded_art, loaded_meta = self._load_verified_artifact(
                dataset.user_id, "isolation_forest", dataset.data_fingerprint
            )
            if isinstance(loaded_art, TrainedAnomalyArtifact) and loaded_meta:
                iforest_artifact = loaded_art
                iforest_cache_hit = True
                iforest_trained_at = datetime.fromisoformat(loaded_meta["trained_at"])

        if iforest_artifact is None and settings.ML_ENABLED:
            model_ver = f"iforest-{dataset.data_fingerprint[:8]}"
            iforest_artifact = train_isolation_forest(dataset, model_version=model_ver)
            if iforest_artifact is not None:
                iforest_trained_at = datetime.now(UTC)
                self._save_verified_artifact(
                    dataset.user_id,
                    "isolation_forest",
                    iforest_artifact,
                    {
                        "user_id": user_key,
                        "data_fingerprint": dataset.data_fingerprint,
                        "trained_at": iforest_trained_at.isoformat(),
                        "model_version": model_ver,
                        "sample_count": iforest_artifact.sample_count,
                    },
                )

        anomalies = detect_anomalies(
            dataset,
            artifact=iforest_artifact,
            model_version=iforest_artifact.model_version if iforest_artifact else "rules-fallback-v1",
        )
        forecast = forecast_expenses(
            dataset,
            model_version=f"ridge-{dataset.data_fingerprint[:8]}",
        )
        recurring = detect_recurring_expenses(dataset)
        patterns = analyze_spending_patterns(dataset, recurring=recurring)
        budgets = recommend_budgets(dataset, forecast=forecast, recurring=recurring)
        goal_proj = project_savings_goals(dataset, forecast=forecast)
        health = compute_financial_health_score(
            dataset, budgets=budgets, goals_proj=goal_proj
        )

        models_meta = [
            ModelArtifactMetadata(
                model_name="isolation_forest",
                model_version=anomalies.model_version,
                trained_at=iforest_trained_at,
                sample_count=anomalies.analyzed_transaction_count,
                cache_hit=iforest_cache_hit,
                invalidated=was_invalidated,
                sufficient_data=anomalies.sufficient_data,
                evaluation_metrics={"flagged_count": len(anomalies.anomalies)},
            ),
            ModelArtifactMetadata(
                model_name="expense_forecasting",
                model_version=forecast.model_version,
                trained_at=datetime.now(UTC) if forecast.sufficient_data else None,
                sample_count=forecast.history_months_available,
                cache_hit=False,
                invalidated=was_invalidated,
                sufficient_data=forecast.sufficient_data,
                evaluation_metrics=(
                    forecast.evaluation.model_dump(by_alias=True, mode="json")
                    if forecast.evaluation
                    else {}
                ),
            ),
            ModelArtifactMetadata(
                model_name="spending_clustering",
                model_version="kmeans-v1" if patterns.sufficient_data else "descriptive-v1",
                trained_at=datetime.now(UTC) if patterns.sufficient_data else None,
                sample_count=len(dataset.expense_df),
                cache_hit=False,
                invalidated=was_invalidated,
                sufficient_data=patterns.sufficient_data,
                evaluation_metrics=(
                    {"silhouette_score": patterns.silhouette_score, "clusters": patterns.cluster_count}
                    if patterns.silhouette_score is not None
                    else {"clusters": patterns.cluster_count}
                ),
            ),
        ]

        overview = AnalyticsOverviewResponse(
            anomalies=anomalies,
            expense_forecast=forecast,
            recurring_expenses=recurring,
            spending_patterns=patterns,
            budget_recommendations=budgets,
            goal_projections=goal_proj,
            financial_health=health,
            models=models_meta,
        )

        self._invalidated_users.discard(user_key)
        self._memory_cache[user_key] = {
            "fingerprint": dataset.data_fingerprint,
            "cached_at": datetime.now(UTC),
            "overview": overview,
        }
        self._memory_cache.move_to_end(user_key)
        while len(self._memory_cache) > self._max_cached_users:
            evicted_key, _ = self._memory_cache.popitem(last=False)
            evicted_lock = self._user_locks.get(evicted_key)
            if evicted_lock is not None and not evicted_lock.locked():
                self._user_locks.pop(evicted_key, None)
        return overview

    async def get_overview(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        *,
        sync_alerts: bool = True,
    ) -> AnalyticsOverviewResponse:
        """Load user-owned PostgreSQL data and execute CPU ML work off the async event loop."""
        lock = self._lock_for_user(user_id)
        async with lock:
            dataset = await load_user_preprocessed_dataset(db, user_id)
            overview = await asyncio.to_thread(
                self._compute_analytics_sync, dataset, force_retrain=False
            )

        if sync_alerts:
            await sync_anomaly_smart_alerts(db, user_id, overview.anomalies)
            await self._sync_recurring_reminders(db, user_id, overview.recurring_expenses)

        return overview

    async def retrain_user_models(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
    ) -> RetrainAnalyticsResponse:
        """Explicitly invalidate and retrain per-user ML models safely under lock."""
        lock = self._lock_for_user(user_id)
        async with lock:
            self.invalidate_user_models(user_id)
            dataset = await load_user_preprocessed_dataset(db, user_id)
            overview = await asyncio.to_thread(
                self._compute_analytics_sync, dataset, force_retrain=True
            )
        return RetrainAnalyticsResponse(
            retrained_at=datetime.now(UTC),
            data_fingerprint=dataset.data_fingerprint,
            models=overview.models,
        )

    @staticmethod
    async def _sync_recurring_reminders(
        db: AsyncSession,
        user_id: uuid.UUID,
        recurring: RecurringExpensesResponse,
    ) -> int:
        today = datetime.now(UTC).date()
        created = 0
        for item in recurring.items[:3]:
            days_until = (item.estimated_next_payment_date - today).days
            if 0 <= days_until <= 7 and item.confidence >= 0.70:
                alert = await create_alert_if_unique(
                    db,
                    user_id=user_id,
                    title=f"Upcoming Recurring Bill: {item.normalized_description.title()}",
                    message=(
                        f"Expected {item.frequency} charge of ~₹{item.recurring_amount:,.2f} "
                        f"around {item.estimated_next_payment_date.isoformat()}."
                    ),
                    alert_type="info",
                    dedupe_unread_only=True,
                )
                if alert is not None:
                    created += 1
        if created > 0:
            await db.commit()
        return created

    def reset_all_caches(self) -> None:
        """Clear all in-memory caches (intended for test isolation)."""
        self._memory_cache.clear()
        self._invalidated_users.clear()


ml_model_manager = MLModelManager()


def get_ml_model_manager() -> MLModelManager:
    """FastAPI dependency returning the singleton per-user ML model manager."""
    return ml_model_manager
