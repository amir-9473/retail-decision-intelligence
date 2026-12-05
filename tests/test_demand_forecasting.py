import numpy as np
import pandas as pd
import pytest

from retail_intelligence.forecasting.evaluation import (
    apply_quantiles,
    choose_on_validation,
    common_sarima_rows,
    error_metrics,
    residual_quantiles,
)
from retail_intelligence.forecasting.features import (
    FEATURES,
    build_features,
    training_examples,
)
from retail_intelligence.forecasting.models import explain_holdout, fit_global_model
from retail_intelligence.forecasting.panel import (
    CATEGORY_COLUMNS,
    PANEL_COLUMNS,
    ForecastConfig,
    evaluation_origins,
    select_products,
)


def _panel() -> pd.DataFrame:
    rows = []
    for product in (1, 2):
        for week in range(1, 81):
            rows.append(
                {
                    "product_id": product,
                    "week_no": week,
                    "sales_quantity": float(product * 100 + week),
                    "paid_price": 2.5,
                    "discount_rate": 0.1,
                    "promotion_store_count": 5.0,
                    "display_share": 0.2,
                    "mailer_share": 0.8,
                    "product_code": product - 1,
                    "department_code": 0,
                    "commodity_code": 0,
                }
            )
    return pd.DataFrame(rows)


def test_origins_create_three_validation_windows_and_a_disjoint_holdout() -> None:
    config = ForecastConfig()
    origins = evaluation_origins(21, 101, config)
    assert origins == [85, 89, 93, 97]
    windows = [
        set(range(origin + 1, origin + config.horizon + 1)) for origin in origins
    ]
    assert len(set.union(*windows)) == 16
    assert windows[-1] == {98, 99, 100, 101}


def test_future_sales_prices_and_promotions_cannot_change_origin_features() -> None:
    panel = _panel()
    config = ForecastConfig(start_week=1)
    original = build_features(panel, config)
    changed = panel.copy()
    changed.loc[changed["week_no"].gt(65), PANEL_COLUMNS] = 9999
    revised = build_features(changed, config)
    earlier = original["origin_week"].le(65)
    pd.testing.assert_frame_equal(
        original.loc[earlier, FEATURES], revised.loc[earlier, FEATURES]
    )
    assert not original.loc[original["origin_week"].eq(65), "actual"].equals(
        revised.loc[revised["origin_week"].eq(65), "actual"]
    )
    training = training_examples(revised, 65, 1)
    assert training["target_week"].max() == 65
    assert training["origin_week"].min() == 8
    pd.testing.assert_frame_equal(training, training_examples(original, 65, 1))


def test_missing_weeks_remain_missing_and_seasonal_naive_has_a_past_only_fallback() -> (
    None
):
    panel = _panel()
    panel.loc[
        panel["product_id"].eq(1) & panel["week_no"].isin([14, 58, 59, 60, 61, 62]),
        "sales_quantity",
    ] = np.nan
    features = build_features(panel, ForecastConfig(start_week=1))
    row = features.loc[
        features["product_id"].eq(1)
        & features["origin_week"].eq(61)
        & features["horizon"].eq(1)
    ].iloc[0]
    assert np.isnan(row["actual"])
    assert np.isnan(row["sales_at_origin"])
    assert np.isnan(row["sales_mean_4w"])
    assert row["moving_average"] == 157
    assert row["seasonal_naive"] == 110  # Week 62 minus 52.
    missing_annual = features.loc[
        features["product_id"].eq(1)
        & features["origin_week"].eq(65)
        & features["horizon"].eq(1)
    ].iloc[0]
    assert missing_annual["seasonal_used_fallback"]
    assert missing_annual["seasonal_naive"] == missing_annual["moving_average"]
    assert set(CATEGORY_COLUMNS).issubset(features.columns)


def test_cohort_is_selected_by_coverage_and_revenue_before_first_origin() -> None:
    config = ForecastConfig(start_week=1, max_products=1)
    catalog = pd.DataFrame(
        {
            "product_id": [1, 2, 3],
            "department": ["GROCERY"] * 3,
            "commodity_desc": ["FOOD"] * 3,
        }
    )
    sales = pd.DataFrame(
        [
            {
                "product_id": product,
                "week_no": week,
                "day": (week - 1) * 7 + 1,
                "sales_quantity": 1,
                "sales_revenue_cents": price,
            }
            for product, weeks, price in [
                (1, range(1, 11), 200),
                (2, range(1, 11), 100),
                (3, range(1, 5), 10_000),
                (2, [11], 10_000),
            ]
            for week in weeks
        ]
    )
    chosen, coverage = select_products(sales, catalog, 10, config)
    assert chosen["product_id"].tolist() == [1]
    assert coverage["products_meeting_coverage"] == 2


def test_metrics_handle_missing_targets_and_zero_scales() -> None:
    result = error_metrics(
        pd.Series([0.0, 0.0, np.nan, 10]),
        pd.Series([3.0, 0.0, 500.0, np.nan]),
        pd.Series([0.0, np.nan, 2, 2]),
    )
    assert result["scored_rows"] == 2
    assert result["observed_targets"] == 3
    assert result["mae"] == 1.5
    assert result["rmse"] == pytest.approx((9 / 2) ** 0.5)
    assert result["wape"] is None
    assert result["mase"] is None


def test_model_choice_ignores_holdout_scores() -> None:
    rows = [
        {
            "split": split,
            "model": model,
            "wape": error,
            "scored_rows": 10,
            "observed_targets": 10,
        }
        for split, scores in (
            ("validation", [0.4, 0.3, 0.2]),
            ("holdout", [0.1, 0.2, 0.9]),
        )
        for model, error in zip(
            ["seasonal_naive", "moving_average", "lightgbm"], scores, strict=True
        )
    ]
    assert choose_on_validation(pd.DataFrame(rows)) == "lightgbm"


def test_interval_offsets_exclude_historical_comparison() -> None:
    rows = pd.DataFrame(
        {
            "split": ["validation"] * 20 + ["holdout"],
            "model": ["moving_average"] * 21,
            "horizon": [1] * 21,
            "actual": [8.0] * 20 + [1000.0],
            "prediction": [10.0] * 21,
        }
    )
    offsets = residual_quantiles(rows, "moving_average")
    assert offsets.iloc[0]["calibration_rows"] == 20
    bounds = apply_quantiles(
        pd.DataFrame({"horizon": [1, 2], "prediction": [1.0, 10.0]}), offsets
    )
    assert bounds.loc[0, ["p10", "p50", "p90"]].tolist() == [0, 0, 0]
    assert pd.isna(bounds.loc[1, "p90"])


def test_sarima_comparison_requires_every_model_on_the_same_targets() -> None:
    predictions = pd.DataFrame(
        [
            {
                "product_id": 1,
                "origin_week": 60,
                "target_week": 60 + horizon,
                "horizon": horizon,
                "model": model,
                "actual": 100,
                "prediction": np.nan
                if horizon == 2 and model == "moving_average"
                else 90,
            }
            for horizon in (1, 2)
            for model in ("seasonal_naive", "moving_average", "lightgbm", "sarima")
        ]
    )
    matched = common_sarima_rows(predictions)
    assert len(matched) == 4
    assert matched["target_week"].unique().tolist() == [61]


def test_shap_sample_keeps_period_keys_and_feature_contributions_separate() -> None:
    config = ForecastConfig(start_week=1, threads=1)
    features = build_features(_panel(), config)
    model, _ = fit_global_model(features, 65, config)
    holdout = features.loc[features["origin_week"].eq(65)]
    _, samples, check = explain_holdout(model, holdout, config)
    assert check["sample_rows"] == len(holdout)
    assert check["max_additivity_error"] < 1e-8
    assert {"horizon", "target_week", "shap_horizon", "shap_target_week"}.issubset(
        samples.columns
    )
