"""Leakage-free numerical feature engineering from cleaned user financial data."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

import numpy as np
import pandas as pd

from app.ml.preprocessing import ALL_TX_CATEGORIES, ESSENTIAL_CATEGORIES, PreprocessedUserDataset

CATEGORY_TO_CODE: dict[str, int] = {cat: idx for idx, cat in enumerate(ALL_TX_CATEGORIES)}


def engineer_expense_features(
    dataset: PreprocessedUserDataset,
) -> tuple[np.ndarray, list[str], pd.DataFrame]:
    """Compute chronological, leakage-free transaction features for anomaly & clustering models."""
    df = dataset.expense_df
    if df.empty:
        return np.empty((0, 12), dtype=np.float64), [], df.copy()

    work = df.copy()
    amounts = work["amount"].astype(float).tolist()
    dates: list[date] = work["occurred_on"].tolist()
    categories: list[str] = work["category"].tolist()
    descs: list[str] = work["normalized_description"].tolist()

    # Chronological prior-window accumulators prevent future leakage and self-masking.
    prior_all_amounts: list[float] = []
    prior_cat_amounts: dict[str, list[float]] = defaultdict(list)
    prior_dates_7d: list[date] = []
    prior_cat_dates_30d: dict[str, list[date]] = defaultdict(list)
    last_desc_date: dict[str, date] = {}

    log_amounts: list[float] = []
    z_global: list[float] = []
    ratio_cat_median: list[float] = []
    rolling_7d_count: list[float] = []
    rolling_30d_mean: list[float] = []
    cat_freq_30d: list[float] = []
    days_since_same_desc: list[float] = []
    day_of_week_norm: list[float] = []
    day_of_month_norm: list[float] = []
    is_weekend: list[float] = []
    is_essential: list[float] = []
    cat_code: list[float] = []

    for amt, tx_date, cat, desc in zip(amounts, dates, categories, descs):
        log_amt = float(np.log1p(max(0.0, amt)))
        log_amounts.append(log_amt)

        # Prior global z-score
        if len(prior_all_amounts) >= 3:
            mean_g = float(np.mean(prior_all_amounts))
            std_g = float(np.std(prior_all_amounts))
            z_g = (amt - mean_g) / std_g if std_g > 1e-6 else (amt - mean_g) / max(1.0, mean_g)
        else:
            z_g = 0.0
        z_global.append(float(np.clip(z_g, -10.0, 10.0)))

        # Prior category median ratio
        cat_hist = prior_cat_amounts[cat]
        if len(cat_hist) >= 2:
            med_c = float(np.median(cat_hist))
            ratio_c = amt / med_c if med_c > 1e-6 else 1.0
        elif prior_all_amounts:
            med_g = float(np.median(prior_all_amounts))
            ratio_c = amt / med_g if med_g > 1e-6 else 1.0
        else:
            ratio_c = 1.0
        ratio_cat_median.append(float(np.clip(ratio_c, 0.0, 20.0)))

        # Rolling 7d count & 30d mean prior to current transaction
        cnt_7d = sum(1 for d in prior_dates_7d if 0 <= (tx_date - d).days <= 7)
        rolling_7d_count.append(float(cnt_7d))

        recent_30d_vals = [
            val
            for d, val in zip(prior_dates_7d, prior_all_amounts)
            if 0 <= (tx_date - d).days <= 30
        ]
        rolling_30d_mean.append(
            float(np.log1p(np.mean(recent_30d_vals))) if recent_30d_vals else log_amt
        )

        # Category frequency in trailing 30d window
        cat_30d = sum(1 for d in prior_cat_dates_30d[cat] if 0 <= (tx_date - d).days <= 30)
        cat_freq_30d.append(float(cat_30d))

        # Days since same normalized description (captures recurring or sudden duplicate charges)
        prev_d = last_desc_date.get(desc)
        days_since_same_desc.append(float((tx_date - prev_d).days) if prev_d else 90.0)

        # Date-time calendar features
        dow = tx_date.weekday()
        day_of_week_norm.append(float(dow) / 6.0)
        day_of_month_norm.append(float(tx_date.day - 1) / 30.0)
        is_weekend.append(1.0 if dow >= 5 else 0.0)
        is_essential.append(1.0 if cat in ESSENTIAL_CATEGORIES else 0.0)
        cat_code.append(float(CATEGORY_TO_CODE.get(cat, len(CATEGORY_TO_CODE))))

        # Update accumulators strictly AFTER computing features for row t
        prior_all_amounts.append(amt)
        prior_cat_amounts[cat].append(amt)
        prior_dates_7d.append(tx_date)
        prior_cat_dates_30d[cat].append(tx_date)
        last_desc_date[desc] = tx_date

    work["feat_log_amount"] = log_amounts
    work["feat_z_global"] = z_global
    work["feat_ratio_cat_median"] = ratio_cat_median
    work["feat_rolling_7d_count"] = rolling_7d_count
    work["feat_rolling_30d_log_mean"] = rolling_30d_mean
    work["feat_cat_freq_30d"] = cat_freq_30d
    work["feat_days_since_same_desc"] = days_since_same_desc
    work["feat_day_of_week_norm"] = day_of_week_norm
    work["feat_day_of_month_norm"] = day_of_month_norm
    work["feat_is_weekend"] = is_weekend
    work["feat_is_essential"] = is_essential
    work["feat_category_code"] = cat_code

    feature_names = [
        "feat_log_amount",
        "feat_z_global",
        "feat_ratio_cat_median",
        "feat_rolling_7d_count",
        "feat_rolling_30d_log_mean",
        "feat_cat_freq_30d",
        "feat_days_since_same_desc",
        "feat_day_of_week_norm",
        "feat_day_of_month_norm",
        "feat_is_weekend",
        "feat_is_essential",
        "feat_category_code",
    ]

    matrix = work[feature_names].fillna(0.0).to_numpy(dtype=np.float64)
    return matrix, feature_names, work


def compute_monthly_forecast_features(monthly_df: pd.DataFrame) -> np.ndarray:
    """Build deterministic time-trend + cyclical seasonal feature matrix from monthly_df."""
    if monthly_df.empty:
        return np.empty((0, 4), dtype=np.float64)

    idx = monthly_df["month_index"].to_numpy(dtype=np.float64)
    month_nums = monthly_df["month_num"].to_numpy(dtype=np.float64)
    angles = 2.0 * np.pi * (month_nums - 1.0) / 12.0
    sin_m = np.sin(angles)
    cos_m = np.cos(angles)
    lag_exp = (
        monthly_df["expense"]
        .astype(float)
        .shift(1)
        .fillna(float(monthly_df["expense"].astype(float).iloc[0]))
        .to_numpy(dtype=np.float64)
    )
    return np.column_stack([idx, sin_m, cos_m, lag_exp])
