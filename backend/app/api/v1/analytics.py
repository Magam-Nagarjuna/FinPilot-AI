"""Predictive Financial Analytics REST endpoints powered by per-user Scikit-learn models."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import rate_limit_analytics, rate_limit_analytics_retrain
from app.ml.expense_forecasting import forecast_expenses
from app.ml.model_manager import MLModelManager, get_ml_model_manager
from app.ml.preprocessing import load_user_preprocessed_dataset
from app.models.user import User
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    AnomalyDetectionResponse,
    BudgetRecommendationsResponse,
    ExpenseForecastResponse,
    FinancialHealthResponse,
    GoalProjectionsResponse,
    RecurringExpensesResponse,
    RetrainAnalyticsResponse,
    SpendingPatternsResponse,
)

router = APIRouter(prefix="/analytics", tags=["Predictive Analytics & ML"])


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    summary="Retrieve full per-user predictive financial analytics overview",
)
async def get_analytics_overview(
    sync_alerts: bool = Query(default=True),
    current_user: User = Depends(rate_limit_analytics),
    db: AsyncSession = Depends(get_db),
    manager: MLModelManager = Depends(get_ml_model_manager),
) -> AnalyticsOverviewResponse:
    return await manager.get_overview(db, current_user.id, sync_alerts=sync_alerts)


@router.get(
    "/anomalies",
    response_model=AnomalyDetectionResponse,
    summary="Detect unusual spending transactions via Isolation Forest or rule fallback",
)
async def get_anomaly_predictions(
    sync_alerts: bool = Query(default=True),
    current_user: User = Depends(rate_limit_analytics),
    db: AsyncSession = Depends(get_db),
    manager: MLModelManager = Depends(get_ml_model_manager),
) -> AnomalyDetectionResponse:
    overview = await manager.get_overview(db, current_user.id, sync_alerts=sync_alerts)
    return overview.anomalies


@router.get(
    "/expense-forecast",
    response_model=ExpenseForecastResponse,
    summary="Forecast next-month and multi-month expenses with baseline evaluation",
)
async def get_expense_forecast(
    months: int = Query(default=3, ge=1, le=6),
    current_user: User = Depends(rate_limit_analytics),
    db: AsyncSession = Depends(get_db),
    manager: MLModelManager = Depends(get_ml_model_manager),
) -> ExpenseForecastResponse:
    if months == 3:
        overview = await manager.get_overview(db, current_user.id, sync_alerts=False)
        return overview.expense_forecast
    dataset = await load_user_preprocessed_dataset(db, current_user.id)
    return forecast_expenses(dataset, horizon_months=months)


@router.get(
    "/recurring-expenses",
    response_model=RecurringExpensesResponse,
    summary="Identify recurring subscriptions and scheduled bills",
)
async def get_recurring_expenses(
    current_user: User = Depends(rate_limit_analytics),
    db: AsyncSession = Depends(get_db),
    manager: MLModelManager = Depends(get_ml_model_manager),
) -> RecurringExpensesResponse:
    overview = await manager.get_overview(db, current_user.id, sync_alerts=False)
    return overview.recurring_expenses


@router.get(
    "/spending-patterns",
    response_model=SpendingPatternsResponse,
    summary="Segment spending behaviors via K-Means clustering or descriptive fallback",
)
async def get_spending_patterns(
    current_user: User = Depends(rate_limit_analytics),
    db: AsyncSession = Depends(get_db),
    manager: MLModelManager = Depends(get_ml_model_manager),
) -> SpendingPatternsResponse:
    overview = await manager.get_overview(db, current_user.id, sync_alerts=False)
    return overview.spending_patterns


@router.get(
    "/budget-recommendations",
    response_model=BudgetRecommendationsResponse,
    summary="Generate grounded monthly category budget allocations",
)
async def get_budget_recommendations(
    current_user: User = Depends(rate_limit_analytics),
    db: AsyncSession = Depends(get_db),
    manager: MLModelManager = Depends(get_ml_model_manager),
) -> BudgetRecommendationsResponse:
    overview = await manager.get_overview(db, current_user.id, sync_alerts=False)
    return overview.budget_recommendations


@router.get(
    "/goal-projections",
    response_model=GoalProjectionsResponse,
    summary="Project completion dates and contribution scenarios for savings goals",
)
async def get_goal_projections(
    current_user: User = Depends(rate_limit_analytics),
    db: AsyncSession = Depends(get_db),
    manager: MLModelManager = Depends(get_ml_model_manager),
) -> GoalProjectionsResponse:
    overview = await manager.get_overview(db, current_user.id, sync_alerts=False)
    return overview.goal_projections


@router.get(
    "/financial-health",
    response_model=FinancialHealthResponse,
    summary="Compute explainable 0-100 financial wellness score",
)
async def get_financial_health(
    current_user: User = Depends(rate_limit_analytics),
    db: AsyncSession = Depends(get_db),
    manager: MLModelManager = Depends(get_ml_model_manager),
) -> FinancialHealthResponse:
    overview = await manager.get_overview(db, current_user.id, sync_alerts=False)
    return overview.financial_health


@router.post(
    "/retrain",
    response_model=RetrainAnalyticsResponse,
    summary="Explicitly invalidate and retrain per-user ML models",
)
async def retrain_user_models(
    current_user: User = Depends(rate_limit_analytics_retrain),
    db: AsyncSession = Depends(get_db),
    manager: MLModelManager = Depends(get_ml_model_manager),
) -> RetrainAnalyticsResponse:
    return await manager.retrain_user_models(db, current_user.id)
