"""Chronological regression + seasonal baseline expense & cashflow forecasting."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import numpy as np
from sklearn.linear_model import Ridge

from app.core.config import settings
from app.ml.feature_engineering import compute_monthly_forecast_features
from app.ml.preprocessing import PreprocessedUserDataset, q_money
from app.schemas.analytics import (
    CategoryForecastItem,
    ExpenseForecastPoint,
    ExpenseForecastResponse,
    ForecastEvaluationMetrics,
)


def _advance_month(base: date, offset: int) -> date:
    month_idx = (base.month - 1) + offset
    year = base.year + month_idx // 12
    month = (month_idx % 12) + 1
    return date(year, month, 1)


def _compute_category_forecasts(dataset: PreprocessedUserDataset) -> list[CategoryForecastItem]:
    if dataset.expense_df.empty or dataset.monthly_df.empty:
        return []

    months_list = dataset.monthly_df["year_month"].tolist()
    num_months = max(1, len(months_list))
    recent_cut = set(months_list[-2:]) if num_months >= 2 else set(months_list)
    older_cut = set(months_list[:-2]) if num_months >= 3 else set()

    df = dataset.expense_df
    items: list[CategoryForecastItem] = []
    for cat, group in df.groupby("category"):
        total_spend = sum((q_money(v) for v in group["amount_decimal"]), Decimal("0.00"))
        avg_monthly = q_money(total_spend / Decimal(num_months))

        recent_spend = sum(
            (q_money(v) for v in group[group["year_month"].isin(recent_cut)]["amount_decimal"]),
            Decimal("0.00"),
        )
        recent_monthly = q_money(recent_spend / Decimal(len(recent_cut)))

        if older_cut:
            older_spend = sum(
                (q_money(v) for v in group[group["year_month"].isin(older_cut)]["amount_decimal"]),
                Decimal("0.00"),
            )
            older_monthly = q_money(older_spend / Decimal(len(older_cut)))
        else:
            older_monthly = avg_monthly

        # Weighted blend between overall average and recent trajectory.
        predicted = q_money((avg_monthly * Decimal("0.45")) + (recent_monthly * Decimal("0.55")))

        if older_monthly > Decimal("0.00"):
            delta_ratio = (recent_monthly - older_monthly) / older_monthly
            if delta_ratio >= Decimal("0.10"):
                trend = "up"
            elif delta_ratio <= Decimal("-0.10"):
                trend = "down"
            else:
                trend = "stable"
        else:
            trend = "stable"

        items.append(
            CategoryForecastItem(
                category=str(cat),
                current_monthly_average=avg_monthly,
                predicted_next_month=predicted,
                trend_direction=trend,  # type: ignore[arg-type]
            )
        )

    items.sort(key=lambda x: x.predicted_next_month, reverse=True)
    return items


def forecast_expenses(
    dataset: PreprocessedUserDataset,
    *,
    horizon_months: int | None = None,
    model_version: str = "ridge-forecast-v1",
) -> ExpenseForecastResponse:
    """Forecast next-month and upcoming multi-month expenses with chronological evaluation."""
    min_months = max(3, int(settings.ML_MIN_FORECAST_HISTORY_MONTHS))
    horizon = max(1, min(6, int(horizon_months if horizon_months is not None else settings.ML_FORECAST_MONTHS)))
    mdf = dataset.monthly_df
    history_count = int(len(mdf))

    if history_count == 0:
        return ExpenseForecastResponse(
            method="insufficient_data",
            sufficient_data=False,
            minimum_months_required=min_months,
            history_months_available=0,
            next_month_expense=Decimal("0.00"),
            upcoming_three_month_total=Decimal("0.00"),
            monthly_points=[],
            category_forecasts=[],
            evaluation=None,
            model_version="none",
            disclaimer=(
                "No transaction history available to forecast future expenses. "
                "Add transactions across multiple months to unlock regression forecasting."
            ),
        )

    last_ym = str(mdf.iloc[-1]["year_month"])
    yr, mo = (int(p) for p in last_ym.split("-"))
    last_month_date = date(yr, mo, 1)

    expenses_arr = mdf["expense"].to_numpy(dtype=np.float64)
    incomes_arr = mdf["income"].to_numpy(dtype=np.float64)
    cat_forecasts = _compute_category_forecasts(dataset)

    if settings.ML_ENABLED and history_count >= min_months:
        X = compute_monthly_forecast_features(mdf)
        test_k = min(2, max(1, history_count // 4))
        train_n = history_count - test_k

        eval_metrics: ForecastEvaluationMetrics | None = None
        residual_std = 0.0

        if train_n >= 3:
            X_train, y_train = X[:train_n], expenses_arr[:train_n]
            X_test, y_test = X[train_n:], expenses_arr[train_n:]

            eval_reg = Ridge(alpha=1.0)
            eval_reg.fit(X_train, y_train)
            y_pred = np.maximum(0.0, eval_reg.predict(X_test))

            baseline_val = float(np.mean(y_train))
            y_base = np.full_like(y_test, baseline_val)

            abs_err = np.abs(y_test - y_pred)
            mae = float(np.mean(abs_err))
            rmse = float(np.sqrt(np.mean((y_test - y_pred) ** 2)))

            base_mae = float(np.mean(np.abs(y_test - y_base)))
            base_rmse = float(np.sqrt(np.mean((y_test - y_base) ** 2)))

            # Compute MAPE ONLY where every test month has positive actual spend.
            mape_val: float | None = None
            if np.all(y_test > 1e-6):
                mape_val = round(float(np.mean(abs_err / y_test) * 100.0), 2)

            eval_metrics = ForecastEvaluationMetrics(
                model_name="ridge_seasonal_regression",
                baseline_name="historical_mean_baseline",
                mae=q_money(mae),
                rmse=q_money(rmse),
                mape=mape_val,
                baseline_mae=q_money(base_mae),
                baseline_rmse=q_money(base_rmse),
                test_months_evaluated=int(test_k),
                beats_baseline=bool(mae <= base_mae + 1e-6),
            )

        # Fit final models on full available history.
        exp_model = Ridge(alpha=1.0)
        exp_model.fit(X, expenses_arr)
        fit_residuals = expenses_arr - np.maximum(0.0, exp_model.predict(X))
        residual_std = float(np.std(fit_residuals)) if len(fit_residuals) > 1 else 0.0

        inc_model = Ridge(alpha=1.0)
        inc_model.fit(X[:, :3], incomes_arr)

        # Iterative multi-step horizon prediction feeding predicted lag safely.
        prev_lag = float(expenses_arr[-1])
        last_idx = float(mdf["month_index"].iloc[-1])
        monthly_points: list[ExpenseForecastPoint] = []

        for step in range(1, horizon + 1):
            target_date = _advance_month(last_month_date, step)
            angle = 2.0 * np.pi * float(target_date.month - 1) / 12.0
            x_step = np.array(
                [[last_idx + step, float(np.sin(angle)), float(np.cos(angle)), prev_lag]],
                dtype=np.float64,
            )
            pred_exp = max(0.0, float(exp_model.predict(x_step)[0]))
            pred_inc = max(0.0, float(inc_model.predict(x_step[:, :3])[0]))
            prev_lag = pred_exp

            exp_dec = q_money(pred_exp)
            inc_dec = q_money(pred_inc)
            cashflow_dec = q_money(inc_dec - exp_dec)
            savings_dec = max(Decimal("0.00"), cashflow_dec)

            lower = (
                q_money(max(0.0, pred_exp - 1.28 * residual_std))
                if residual_std > 1e-6
                else None
            )
            upper = (
                q_money(pred_exp + 1.28 * residual_std)
                if residual_std > 1e-6
                else None
            )

            monthly_points.append(
                ExpenseForecastPoint(
                    month=f"{target_date.year:04d}-{target_date.month:02d}",
                    month_label=target_date.strftime("%b %Y"),
                    predicted_expense=exp_dec,
                    predicted_income=inc_dec,
                    predicted_cashflow=cashflow_dec,
                    potential_savings=savings_dec,
                    lower_bound=lower,
                    upper_bound=upper,
                )
            )

        next_exp = monthly_points[0].predicted_expense
        three_mo_total = q_money(
            sum((pt.predicted_expense for pt in monthly_points[:3]), Decimal("0.00"))
        )

        return ExpenseForecastResponse(
            method="linear_regression_with_seasonal_baseline",
            sufficient_data=True,
            minimum_months_required=min_months,
            history_months_available=history_count,
            next_month_expense=next_exp,
            upcoming_three_month_total=three_mo_total,
            monthly_points=monthly_points,
            category_forecasts=cat_forecasts,
            evaluation=eval_metrics,
            model_version=model_version,
            disclaimer=(
                "Projections generated via chronological Ridge regression with cyclical seasonality "
                "evaluated against a historical mean baseline. Forecast intervals reflect 80% "
                "empirical residual bands and are not guaranteed outcomes."
            ),
        )

    # Statistical average fallback when history < ML_MIN_FORECAST_HISTORY_MONTHS.
    avg_exp = q_money(float(np.mean(expenses_arr)))
    avg_inc = q_money(float(np.mean(incomes_arr)))
    avg_cf = q_money(avg_inc - avg_exp)
    avg_sav = max(Decimal("0.00"), avg_cf)

    fallback_points: list[ExpenseForecastPoint] = []
    for step in range(1, horizon + 1):
        target_date = _advance_month(last_month_date, step)
        fallback_points.append(
            ExpenseForecastPoint(
                month=f"{target_date.year:04d}-{target_date.month:02d}",
                month_label=target_date.strftime("%b %Y"),
                predicted_expense=avg_exp,
                predicted_income=avg_inc,
                predicted_cashflow=avg_cf,
                potential_savings=avg_sav,
                lower_bound=None,
                upper_bound=None,
            )
        )

    three_mo_fallback = q_money(
        sum((pt.predicted_expense for pt in fallback_points[:3]), Decimal("0.00"))
    )

    return ExpenseForecastResponse(
        method="statistical_average_fallback",
        sufficient_data=False,
        minimum_months_required=min_months,
        history_months_available=history_count,
        next_month_expense=avg_exp,
        upcoming_three_month_total=three_mo_fallback,
        monthly_points=fallback_points,
        category_forecasts=cat_forecasts,
        evaluation=None,
        model_version="statistical-mean-v1",
        disclaimer=(
            f"Only {history_count} month(s) of history available (minimum {min_months} months for ML "
            "regression). Returning historical average baseline without fabricated trends or intervals."
        ),
    )
