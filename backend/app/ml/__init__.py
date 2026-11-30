"""FinPilot AI Machine Learning & Predictive Financial Analytics package."""

from app.ml.anomaly_detection import detect_anomalies, train_isolation_forest
from app.ml.expense_forecasting import forecast_expenses
from app.ml.financial_health import compute_financial_health_score, project_savings_goals
from app.ml.model_manager import MLModelManager, get_ml_model_manager, ml_model_manager
from app.ml.preprocessing import (
    PreprocessedUserDataset,
    build_preprocessed_dataset,
    load_user_preprocessed_dataset,
)
from app.ml.recurring_expenses import detect_recurring_expenses
from app.ml.spending_analysis import analyze_spending_patterns, recommend_budgets

__all__ = [
    "MLModelManager",
    "PreprocessedUserDataset",
    "analyze_spending_patterns",
    "build_preprocessed_dataset",
    "compute_financial_health_score",
    "detect_anomalies",
    "detect_recurring_expenses",
    "forecast_expenses",
    "get_ml_model_manager",
    "load_user_preprocessed_dataset",
    "ml_model_manager",
    "project_savings_goals",
    "recommend_budgets",
    "train_isolation_forest",
]
