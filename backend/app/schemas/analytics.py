"""Pydantic v2 response schemas for Phase 10 ML and Predictive Financial Analytics."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import Field

from app.schemas.common import CamelSchema, NonNegativeMoney


class AnomalyPredictionItem(CamelSchema):
    """Single ML- or rule-flagged unusual transaction (never confirmed fraud)."""

    transaction_id: uuid.UUID
    title: str
    category: str
    amount: NonNegativeMoney
    occurred_on: date
    anomaly_score: float
    severity: Literal["low", "medium", "high"]
    explanation: str
    detection_method: Literal["isolation_forest", "rule_based_fallback"]
    is_fraud_confirmed: bool = False


class AnomalyDetectionResponse(CamelSchema):
    """Anomaly detection overview with explicit model/fallback metadata."""

    detection_method: Literal["isolation_forest", "rule_based_fallback", "insufficient_data"]
    model_version: str
    sufficient_data: bool
    minimum_transactions_required: int
    analyzed_transaction_count: int
    anomalies: list[AnomalyPredictionItem] = Field(default_factory=list)
    disclaimer: str


class ExpenseForecastPoint(CamelSchema):
    """Projected monthly expense and cashflow horizon point."""

    month: str
    month_label: str
    predicted_expense: NonNegativeMoney
    predicted_income: NonNegativeMoney
    predicted_cashflow: Decimal = Field(max_digits=14, decimal_places=2)
    potential_savings: NonNegativeMoney
    lower_bound: NonNegativeMoney | None = None
    upper_bound: NonNegativeMoney | None = None


class CategoryForecastItem(CamelSchema):
    """Category-level expected monthly expense."""

    category: str
    current_monthly_average: NonNegativeMoney
    predicted_next_month: NonNegativeMoney
    trend_direction: Literal["up", "down", "stable"]


class ForecastEvaluationMetrics(CamelSchema):
    """Chronological holdout evaluation comparing regression model vs historical baseline."""

    model_name: str
    baseline_name: str
    mae: NonNegativeMoney
    rmse: NonNegativeMoney
    mape: float | None = None
    baseline_mae: NonNegativeMoney
    baseline_rmse: NonNegativeMoney
    test_months_evaluated: int
    beats_baseline: bool


class ExpenseForecastResponse(CamelSchema):
    """Next-month and 3-month expense & cashflow projections."""

    method: Literal["linear_regression_with_seasonal_baseline", "statistical_average_fallback", "insufficient_data"]
    sufficient_data: bool
    minimum_months_required: int
    history_months_available: int
    next_month_expense: NonNegativeMoney
    upcoming_three_month_total: NonNegativeMoney
    monthly_points: list[ExpenseForecastPoint] = Field(default_factory=list)
    category_forecasts: list[CategoryForecastItem] = Field(default_factory=list)
    evaluation: ForecastEvaluationMetrics | None = None
    model_version: str
    disclaimer: str


class RecurringExpenseItem(CamelSchema):
    """Detected recurring financial commitment."""

    normalized_description: str
    category: str
    recurring_amount: NonNegativeMoney
    frequency: Literal["weekly", "biweekly", "monthly", "quarterly"]
    average_interval_days: float
    occurrence_count: int
    last_paid_on: date
    estimated_next_payment_date: date
    confidence: float = Field(ge=0.0, le=1.0)


class RecurringExpensesResponse(CamelSchema):
    """Summary of recurring payments (advisory detection only)."""

    items: list[RecurringExpenseItem] = Field(default_factory=list)
    estimated_monthly_commitments: NonNegativeMoney
    detection_method: str
    disclaimer: str


class SpendingClusterSummary(CamelSchema):
    """Cluster or descriptive behavior segment."""

    cluster_id: int
    label: str
    pattern_type: str
    transaction_count: int
    total_amount: NonNegativeMoney
    average_amount: NonNegativeMoney
    share_percent: float
    top_categories: list[str] = Field(default_factory=list)


class SpendingPatternsResponse(CamelSchema):
    """K-Means spending segmentation or transparent descriptive statistics fallback."""

    method: Literal["kmeans_clustering", "descriptive_statistics_fallback", "insufficient_data"]
    sufficient_data: bool
    cluster_count: int
    silhouette_score: float | None = None
    clusters: list[SpendingClusterSummary] = Field(default_factory=list)
    insights: list[str] = Field(default_factory=list)


class CategoryBudgetRecommendation(CamelSchema):
    """Data-driven category budget ceiling without double-counting."""

    category: str
    current_monthly_spend: NonNegativeMoney
    recommended_budget: NonNegativeMoney
    potential_reduction: NonNegativeMoney
    utilization_percent: float
    is_essential: bool


class BudgetRecommendationsResponse(CamelSchema):
    """Grounded monthly budget blueprint derived from income, goals, and forecasts."""

    monthly_income: NonNegativeMoney
    forecasted_expenses: NonNegativeMoney
    essential_spending: NonNegativeMoney
    discretionary_spending: NonNegativeMoney
    recurring_commitments: NonNegativeMoney
    total_recommended_budget: NonNegativeMoney
    total_estimated_savings: NonNegativeMoney
    recommendations: list[CategoryBudgetRecommendation] = Field(default_factory=list)
    disclaimer: str


class GoalScenario(CamelSchema):
    """Alternative monthly contribution scenario for a goal."""

    name: str
    monthly_contribution: NonNegativeMoney
    estimated_completion_date: date | None = None
    months_to_complete: int | None = None


class GoalProjectionItem(CamelSchema):
    """Projection for a single user savings goal (non-binding estimate)."""

    goal_id: uuid.UUID
    goal_name: str
    current_amount: NonNegativeMoney
    target_amount: NonNegativeMoney
    remaining_amount: NonNegativeMoney
    deadline: date
    required_monthly_contribution: NonNegativeMoney
    current_monthly_contribution: NonNegativeMoney
    expected_shortfall: NonNegativeMoney
    estimated_completion_date: date | None = None
    on_track: bool
    scenarios: list[GoalScenario] = Field(default_factory=list)
    projection_note: str


class GoalProjectionsResponse(CamelSchema):
    """Savings goal trajectory analysis."""

    available_monthly_savings: NonNegativeMoney
    projections: list[GoalProjectionItem] = Field(default_factory=list)
    disclaimer: str


class HealthScoreFactor(CamelSchema):
    """Explainable factor contributing to overall financial wellness score."""

    key: str
    name: str
    weight_percent: int
    score: float
    weighted_contribution: float
    available: bool
    explanation: str


class FinancialHealthResponse(CamelSchema):
    """Explainable 0-100 wellness score (not an official credit score)."""

    overall_score: int = Field(ge=0, le=100)
    status_label: Literal["Strong", "Healthy", "Fair", "Needs Attention", "Insufficient Data"]
    factors: list[HealthScoreFactor] = Field(default_factory=list)
    disclaimer: str


class ModelArtifactMetadata(CamelSchema):
    """Per-user model cache, version, timestamp, and evaluation metrics."""

    model_name: str
    model_version: str
    trained_at: datetime | None = None
    sample_count: int
    cache_hit: bool
    invalidated: bool = False
    sufficient_data: bool
    evaluation_metrics: dict[str, Any] = Field(default_factory=dict)


class RetrainAnalyticsResponse(CamelSchema):
    """Explicit retraining summary for the authenticated user."""

    retrained_at: datetime
    data_fingerprint: str
    models: list[ModelArtifactMetadata] = Field(default_factory=list)


class AnalyticsOverviewResponse(CamelSchema):
    """Combined predictive analytics payload for Dashboard and AI grounding."""

    anomalies: AnomalyDetectionResponse
    expense_forecast: ExpenseForecastResponse
    recurring_expenses: RecurringExpensesResponse
    spending_patterns: SpendingPatternsResponse
    budget_recommendations: BudgetRecommendationsResponse
    goal_projections: GoalProjectionsResponse
    financial_health: FinancialHealthResponse
    models: list[ModelArtifactMetadata] = Field(default_factory=list)
