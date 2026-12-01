import numpy as np
import pandas as pd
import pytest

from retail_intelligence.customers.churn import (
    choose_threshold,
    classification_metrics,
    evaluate_churn,
    reliability_bins,
)
from retail_intelligence.customers.households import (
    MODEL_FEATURES,
    CustomerConfig,
    labeled_observation,
    observation_at,
    time_splits,
)
from retail_intelligence.customers.segmentation import (
    kmeans_segments,
    rfm_segments,
    segment_profiles,
)
from retail_intelligence.customers.value import evaluate_revenue, revenue_metrics


def _receipts() -> tuple[pd.DataFrame, pd.DataFrame, CustomerConfig]:
    purchases = pd.DataFrame(
        [
            (1, 1, 4, 800, True),
            (2, 1, 5, 400, True),
            (3, 1, 10, 600, False),
            (4, 1, 11, 900, False),
            (5, 2, 6, 300, False),
            (6, 2, 13, 500, True),
            (7, 3, 11, 100, False),
            (8, 4, 7, 100, False),
            (9, 1, 14, 700, False),
        ],
        columns=[
            "basket_id",
            "household_key",
            "day",
            "sales_revenue_cents",
            "discounted_basket",
        ],
    )
    items = purchases[["household_key", "day"]].assign(
        product_id=[10, 11, 12, 13, 20, 20, 30, 40, 14]
    )
    items = pd.concat([items, items.iloc[[2]]], ignore_index=True)
    return (
        purchases,
        items,
        CustomerConfig(
            observation_days=6, inactivity_days=2, revenue_days=3, threads=1
        ),
    )


def test_receipt_features_and_targets_respect_both_window_boundaries() -> None:
    purchases, items, config = _receipts()
    cutoff = labeled_observation(purchases, items, 10, 13, config).set_index(
        "household_key"
    )
    assert cutoff.index.tolist() == [1, 2, 4]
    assert cutoff.loc[1, MODEL_FEATURES].tolist() == [0, 2, 1000, 500, 2, 0.5, 600]
    assert cutoff.loc[1, ["inactive", "future_revenue_cents"]].tolist() == [0, 900]
    assert cutoff.loc[2, ["inactive", "future_revenue_cents"]].tolist() == [1, 500]
    assert cutoff.loc[4, ["inactive", "future_revenue_cents"]].tolist() == [1, 0]


def test_future_purchases_and_discount_flags_cannot_change_observation_features() -> (
    None
):
    purchases, items, config = _receipts()
    first = labeled_observation(purchases, items, 10, 13, config)
    changed = purchases.loc[purchases["day"].ne(11)].copy()
    revised_items = items.assign(
        product_id=items["product_id"].where(items["day"].le(10), 9999)
    )
    second = labeled_observation(changed, revised_items, 10, 13, config)
    pd.testing.assert_frame_equal(first[MODEL_FEATURES], second[MODEL_FEATURES])
    assert first.loc[first["household_key"].eq(1), "inactive"].item() == 0
    assert second.loc[second["household_key"].eq(1), "inactive"].item() == 1
    assert "inactive" not in observation_at(purchases, items, 14, config)


def test_partial_revenue_followup_cannot_be_labeled() -> None:
    purchases, items, config = _receipts()
    with pytest.raises(ValueError, match="entire follow-up"):
        labeled_observation(purchases, items, 10, 12, config)


def test_temporal_outcomes_mature_before_the_next_calibration_or_evaluation_cutoff() -> (
    None
):
    config = CustomerConfig()
    splits = time_splits(1, 711, config)
    assert splits == {
        "train": [261, 351],
        "calibration": [441],
        "validation": [531],
        "holdout": [621],
    }
    cutoffs = [cutoff for dates in splits.values() for cutoff in dates]
    outcomes = [
        set(range(cutoff + 1, cutoff + config.revenue_days + 1)) for cutoff in cutoffs
    ]
    assert len(set.union(*outcomes)) == 450
    assert max(outcomes[-1]) == 711
    with pytest.raises(ValueError, match="does not cover"):
        time_splits(100, 711, config)


def _households() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "household_key": range(1, 9),
            "cutoff_day": 711,
            "recency_days": [1, 1, 2, 4, 8, 30, 80, 120],
            "frequency": [20, 20, 17, 15, 8, 8, 2, 1],
            "monetary_cents": [80000, 80000, 55000, 42000, 30000, 20000, 5000, 1500],
            "average_basket_cents": [4000, 4000, 3500, 3000, 3800, 2500, 2500, 1500],
            "product_diversity": [120, 120, 100, 80, 46, 34, 20, 8],
            "discounted_basket_share": [0.8, 0.8, 0.5, 0.9, 0.7, 0.1, 0.4, 0.0],
        }
    )


def test_segments_keep_ties_and_cluster_selection_uses_the_measured_silhouette() -> (
    None
):
    rfm = rfm_segments(_households())
    assert rfm.loc[:1, "rfm_segment"].tolist() == ["Champions", "Champions"]
    assert rfm.loc[7, "rfm_segment"] == "Low activity"
    assert (
        rfm.loc[0, ["r_score", "f_score", "m_score"]].tolist()
        == rfm.loc[1, ["r_score", "f_score", "m_score"]].tolist()
    )
    segmented, diagnostics, bundle = kmeans_segments(rfm, 42)
    assert diagnostics["inertia"].is_monotonic_decreasing
    assert bundle["selected_k"] == int(
        diagnostics.sort_values(["silhouette", "k"], ascending=[False, True]).iloc[0][
            "k"
        ]
    )
    assert segment_profiles(segmented, "rfm_segment")["households"].sum() == 8
    assert segment_profiles(segmented, "kmeans_cluster")["households"].sum() == 8


def test_threshold_and_calibration_metrics_use_defined_positive_class() -> None:
    actual = pd.Series([0, 1, 1, 0])
    probability = np.array([0.1, 0.9, 0.8, 0.2])
    threshold = choose_threshold(actual, probability)
    assert threshold == 0.8
    metrics = classification_metrics(actual, probability, probability, threshold)
    assert (metrics["tn"], metrics["fp"], metrics["fn"], metrics["tp"]) == (2, 0, 0, 2)
    assert (
        metrics["average_precision"]
        == metrics["pr_auc_trapezoid"]
        == metrics["roc_auc"]
        == 1.0
    )
    tied = reliability_bins(actual, np.full(4, 0.25))
    assert tied["households"].tolist() == [4]
    assert tied["observed_rate"].tolist() == [0.5]


def test_revenue_error_has_currency_units_and_undefined_zero_denominator() -> None:
    result = revenue_metrics(np.array([0.0, 0.0]), np.array([0.0, 20.0]))
    assert result["mae_usd"] == result["bias_usd"] == 10
    assert result["wape"] is None


def test_holdout_labels_do_not_change_models_thresholds_or_latest_scores() -> None:
    rng = np.random.default_rng(42)
    windows = {}
    for split, day in [
        ("train", 351),
        ("calibration", 441),
        ("validation", 531),
        ("holdout", 621),
    ]:
        n = 160
        data = pd.DataFrame(
            rng.uniform(1, 100, (n, len(MODEL_FEATURES))), columns=MODEL_FEATURES
        )
        data["discounted_basket_share"] /= 100
        data["household_key"] = range(n)
        data["cutoff_day"] = day
        data["inactive"] = (data["recency_days"] + rng.normal(0, 8, n) > 65).astype(int)
        data["future_revenue_cents"] = data["recent_revenue_cents"] * 10
        windows[split] = data
    latest = (
        windows["holdout"]
        .drop(columns=["inactive", "future_revenue_cents"])
        .assign(cutoff_day=711)
    )
    changed = {
        **windows,
        "holdout": windows["holdout"].assign(
            inactive=1 - windows["holdout"]["inactive"], future_revenue_cents=0
        ),
    }
    config = CustomerConfig(threads=1)
    outputs, churn = evaluate_churn(windows, latest, config)
    second, second_churn = evaluate_churn(changed, latest, config)
    assert churn["selected_model"] == second_churn["selected_model"]
    assert churn["thresholds"] == second_churn["thresholds"]
    pd.testing.assert_frame_equal(outputs["churn_scores"], second["churn_scores"])
    assert "inactive" not in outputs["churn_scores"]
    output_value, value = evaluate_revenue(windows, latest)
    second_value, other = evaluate_revenue(changed, latest)
    assert value["selected_model"] == other["selected_model"]
    pd.testing.assert_frame_equal(
        output_value["revenue_scores"], second_value["revenue_scores"]
    )
