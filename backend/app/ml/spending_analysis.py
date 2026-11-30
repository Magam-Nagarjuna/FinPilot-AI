"""K-Means spending clustering (with descriptive fallback) & grounded budget recommendations."""

from __future__ import annotations

from decimal import Decimal

import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from app.core.config import settings
from app.ml.feature_engineering import engineer_expense_features
from app.ml.preprocessing import (
    ESSENTIAL_CATEGORIES,
    PreprocessedUserDataset,
    q_money,
)
from app.schemas.analytics import (
    BudgetRecommendationsResponse,
    CategoryBudgetRecommendation,
    ExpenseForecastResponse,
    RecurringExpensesResponse,
    SpendingClusterSummary,
    SpendingPatternsResponse,
)


def _label_cluster(
    avg_amt: float,
    overall_median: float,
    essential_share: float,
    tx_count: int,
    total_count: int,
    top_cats: list[str],
    recurring_cats: set[str],
) -> tuple[str, str]:
    if any(cat in recurring_cats for cat in top_cats) and essential_share >= 0.45:
        return "Recurring & Core Commitments", "recurring_commitments"
    if essential_share >= 0.65:
        return "Essential Spending", "essential_spending"
    if overall_median > 0 and avg_amt >= overall_median * 2.0 and tx_count <= max(3, int(total_count * 0.25)):
        return "Occasional High-Value Expenses", "occasional_high_value"
    if overall_median > 0 and avg_amt <= overall_median * 0.85 and tx_count >= max(4, int(total_count * 0.25)):
        return "High-Frequency Small Expenses", "high_frequency_small"
    return "Discretionary Lifestyle Spending", "discretionary_spending"


def analyze_spending_patterns(
    dataset: PreprocessedUserDataset,
    recurring: RecurringExpensesResponse | None = None,
) -> SpendingPatternsResponse:
    """Cluster spending patterns via K-Means when sufficient data exists; fallback transparently."""
    df = dataset.expense_df
    if df.empty:
        return SpendingPatternsResponse(
            method="insufficient_data",
            sufficient_data=False,
            cluster_count=0,
            silhouette_score=None,
            clusters=[],
            insights=["No ordinary expense transactions found to segment spending patterns."],
        )

    total_spend = q_money(sum((q_money(v) for v in df["amount_decimal"]), Decimal("0.00")))
    recurring_cats = {item.category for item in (recurring.items if recurring else [])}

    # Check K-Means eligibility: >= 15 expense rows and enough distinct feature points.
    matrix, _, feat_df = engineer_expense_features(dataset)
    cluster_feats = matrix[:, [0, 3, 6, 10]]  # log_amount, rolling_7d_count, days_since_same, is_essential
    distinct_rows = int(np.unique(np.round(cluster_feats, 4), axis=0).shape[0])

    if settings.ML_ENABLED and len(df) >= 15 and distinct_rows >= 4:
        scaler = StandardScaler()
        scaled = scaler.fit_transform(cluster_feats)

        max_k = min(4, len(df) - 1, distinct_rows - 1)
        best_k = 2
        best_score = -1.0
        best_labels: np.ndarray | None = None

        for k in range(2, max_k + 1):
            km = KMeans(n_clusters=k, n_init=10, random_state=42)
            labels = km.fit_predict(scaled)
            if len(set(labels)) < 2:
                continue
            score = float(silhouette_score(scaled, labels))
            if score > best_score:
                best_score = score
                best_k = k
                best_labels = labels

        if best_labels is not None and best_score >= 0.12:
            overall_median = float(df["amount"].median())
            clusters: list[SpendingClusterSummary] = []
            seen_labels: dict[str, int] = {}

            for cid in range(best_k):
                mask = best_labels == cid
                sub = feat_df.loc[mask]
                if sub.empty:
                    continue
                sub_total = q_money(sum((q_money(v) for v in sub["amount_decimal"]), Decimal("0.00")))
                sub_cnt = int(len(sub))
                sub_avg = q_money(sub_total / Decimal(sub_cnt))
                share = round(float(sub_total / total_spend * Decimal("100")), 1) if total_spend > 0 else 0.0
                ess_share = float(sub["feat_is_essential"].mean())
                top_cats = sub["category"].value_counts().head(3).index.tolist()

                label_text, pattern_type = _label_cluster(
                    float(sub_avg),
                    overall_median,
                    ess_share,
                    sub_cnt,
                    int(len(df)),
                    top_cats,
                    recurring_cats,
                )
                if label_text in seen_labels:
                    seen_labels[label_text] += 1
                    label_text = f"{label_text} #{seen_labels[label_text]}"
                else:
                    seen_labels[label_text] = 1

                clusters.append(
                    SpendingClusterSummary(
                        cluster_id=int(cid),
                        label=label_text,
                        pattern_type=pattern_type,
                        transaction_count=sub_cnt,
                        total_amount=sub_total,
                        average_amount=sub_avg,
                        share_percent=share,
                        top_categories=[str(c) for c in top_cats],
                    )
                )

            clusters.sort(key=lambda c: c.total_amount, reverse=True)
            insights = [
                f"K-Means identified {len(clusters)} behavioral segments across {len(df)} expense transactions (silhouette={best_score:.2f}).",
                f"Largest segment: {clusters[0].label} at ₹{clusters[0].total_amount:,.2f} ({clusters[0].share_percent}% of total spend).",
            ]
            return SpendingPatternsResponse(
                method="kmeans_clustering",
                sufficient_data=True,
                cluster_count=len(clusters),
                silhouette_score=round(best_score, 3),
                clusters=clusters,
                insights=insights,
            )

    # Descriptive statistics fallback without forcing weak/undersized K-Means.
    ess_mask = df["category"].isin(ESSENTIAL_CATEGORIES)
    ess_df = df[ess_mask]
    disc_df = df[~ess_mask]

    segments: list[SpendingClusterSummary] = []
    for cid, (lbl, ptype, sub) in enumerate(
        [
            ("Essential Spending", "essential_spending", ess_df),
            ("Discretionary Spending", "discretionary_spending", disc_df),
        ]
    ):
        if sub.empty:
            continue
        sub_total = q_money(sum((q_money(v) for v in sub["amount_decimal"]), Decimal("0.00")))
        sub_cnt = int(len(sub))
        sub_avg = q_money(sub_total / Decimal(sub_cnt))
        share = round(float(sub_total / total_spend * Decimal("100")), 1) if total_spend > 0 else 0.0
        top_cats = sub["category"].value_counts().head(3).index.tolist()
        segments.append(
            SpendingClusterSummary(
                cluster_id=cid,
                label=lbl,
                pattern_type=ptype,
                transaction_count=sub_cnt,
                total_amount=sub_total,
                average_amount=sub_avg,
                share_percent=share,
                top_categories=[str(c) for c in top_cats],
            )
        )

    insights = [
        f"Analyzed {len(df)} expense transactions using transparent descriptive segmentation (minimum 15 diverse expenses required for K-Means clustering).",
    ]
    if segments:
        top_seg = max(segments, key=lambda s: s.total_amount)
        insights.append(
            f"{top_seg.label} accounts for {top_seg.share_percent}% of spending (₹{top_seg.total_amount:,.2f})."
        )

    return SpendingPatternsResponse(
        method="descriptive_statistics_fallback",
        sufficient_data=False,
        cluster_count=len(segments),
        silhouette_score=None,
        clusters=segments,
        insights=insights,
    )


def recommend_budgets(
    dataset: PreprocessedUserDataset,
    *,
    forecast: ExpenseForecastResponse,
    recurring: RecurringExpensesResponse,
) -> BudgetRecommendationsResponse:
    """Build non-overlapping category budgets grounded in income, goals, recurring, and forecasts."""
    monthly_income = dataset.latest_month_income
    if monthly_income <= Decimal("0.00") and len(dataset.monthly_df) > 0:
        incomes = [q_money(v) for v in dataset.monthly_df["income_decimal"] if q_money(v) > Decimal("0.00")]
        if incomes:
            monthly_income = q_money(sum(incomes, Decimal("0.00")) / Decimal(len(incomes)))

    forecast_exp = forecast.next_month_expense
    recurring_total = recurring.estimated_monthly_commitments

    df = dataset.expense_df
    if df.empty or len(dataset.monthly_df) == 0:
        return BudgetRecommendationsResponse(
            monthly_income=monthly_income,
            forecasted_expenses=forecast_exp,
            essential_spending=Decimal("0.00"),
            discretionary_spending=Decimal("0.00"),
            recurring_commitments=recurring_total,
            total_recommended_budget=Decimal("0.00"),
            total_estimated_savings=Decimal("0.00"),
            recommendations=[],
            disclaimer=(
                "Insufficient expense history to compute category budget allocations. "
                "Add transactions across categories to generate grounded budget recommendations."
            ),
        )

    num_months = max(1, len(dataset.monthly_df))
    goal_monthly_target = q_money(
        sum((q_money(g.get("monthly_contribution_target") or "0.00") for g in dataset.goals), Decimal("0.00"))
    )

    # Calculate per-category current monthly spend using exact Decimal sums.
    cat_monthly_spend: dict[str, Decimal] = {}
    for cat, group in df.groupby("category"):
        cat_sum = sum((q_money(v) for v in group["amount_decimal"]), Decimal("0.00"))
        cat_monthly_spend[str(cat)] = q_money(cat_sum / Decimal(num_months))

    essential_spend = q_money(
        sum((amt for cat, amt in cat_monthly_spend.items() if cat in ESSENTIAL_CATEGORIES), Decimal("0.00"))
    )
    discretionary_spend = q_money(
        sum((amt for cat, amt in cat_monthly_spend.items() if cat not in ESSENTIAL_CATEGORIES), Decimal("0.00"))
    )

    # Target safe reduction ratio bounded strictly by actual cashflow/goal needs (no arbitrary slashes).
    need_deficit = (
        max(Decimal("0.00"), (forecast_exp + goal_monthly_target) - monthly_income)
        if monthly_income > Decimal("0.00")
        else Decimal("0.00")
    )
    if discretionary_spend > Decimal("0.00") and need_deficit > Decimal("0.00"):
        reduction_ratio = min(Decimal("0.30"), max(Decimal("0.10"), need_deficit / discretionary_spend))
    else:
        reduction_ratio = Decimal("0.15")

    recommendations: list[CategoryBudgetRecommendation] = []
    total_rec_budget = Decimal("0.00")
    total_est_savings = Decimal("0.00")

    for cat, current_avg in sorted(cat_monthly_spend.items(), key=lambda kv: kv[1], reverse=True):
        is_ess = cat in ESSENTIAL_CATEGORIES
        if is_ess:
            # Preserve essential commitments; apply tiny 5% efficiency buffer only on flexible utilities/transport.
            flex_ratio = Decimal("0.05") if cat in {"Utilities", "Transport"} else Decimal("0.00")
            rec_budget = q_money(current_avg * (Decimal("1.00") - flex_ratio))
        else:
            rec_budget = q_money(current_avg * (Decimal("1.00") - reduction_ratio))

        reduction = q_money(max(Decimal("0.00"), current_avg - rec_budget))
        util_pct = (
            round(float(current_avg / rec_budget * Decimal("100")), 1)
            if rec_budget > Decimal("0.00")
            else 0.0
        )
        total_rec_budget = q_money(total_rec_budget + rec_budget)
        total_est_savings = q_money(total_est_savings + reduction)

        recommendations.append(
            CategoryBudgetRecommendation(
                category=cat,
                current_monthly_spend=current_avg,
                recommended_budget=rec_budget,
                potential_reduction=reduction,
                utilization_percent=util_pct,
                is_essential=is_ess,
            )
        )

    return BudgetRecommendationsResponse(
        monthly_income=monthly_income,
        forecasted_expenses=forecast_exp,
        essential_spending=essential_spend,
        discretionary_spending=discretionary_spend,
        recurring_commitments=recurring_total,
        total_recommended_budget=total_rec_budget,
        total_estimated_savings=total_est_savings,
        recommendations=recommendations,
        disclaimer=(
            "Category budgets are derived once per distinct category from historical spend, recurring "
            "commitments, forecasted expenses, and savings targets without double-counting."
        ),
    )
