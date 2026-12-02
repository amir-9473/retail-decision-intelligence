"""Verify growth calculations with hand-built synthetic receipts and campaigns."""

import pandas as pd
import pytest

from retail_intelligence.growth.basket import basket_rules
from retail_intelligence.growth.campaigns import campaign_tables
from retail_intelligence.growth.cohorts import cohort_tables


def _receipts(rows: list[tuple[int, int, int]]) -> pd.DataFrame:
    return pd.DataFrame(
        rows, columns=["household_key", "day", "sales_revenue_cents"]
    ).assign(
        basket_id=lambda frame: frame.index + 1,
        retailer_discount_cents=5,
        coupon_discount_cents=0,
    )


def test_cohort_counts_zero_activity_and_censored_followup():
    receipts = _receipts(
        [(1, 1, 100), (1, 29, 200), (2, 1, 400), (2, 2, 20), (3, 60, 300)]
    )
    retention, activity, repeat = cohort_tables(receipts, 1, 70)
    retention = retention.set_index(["cohort_period", "age_period"])
    assert retention.loc[(1, 1), "retention_rate"] == 0.5
    assert retention.loc[(1, 2), "active_households"] == 0
    assert pd.isna(retention.loc[(1, 2), "retention_rate"])
    assert pd.isna(retention.loc[(3, 0), "retention_rate"])
    assert activity.loc[0, "active_households"] == 2
    assert activity.loc[0, "repeat_purchase_rate"] == 0.5
    assert activity.loc[2, "observed_days"] == 14
    assert activity["revenue_cents"].sum() == receipts["sales_revenue_cents"].sum()
    assert repeat["eligible_households"].tolist() == [2, 0]
    assert repeat["repeat_households"].tolist() == [2, 0]
    assert repeat["repeat_within_28d_rate"].iloc[0] == 1


def test_complete_inactive_period_uses_zero_and_same_day_receipts_count():
    receipts = _receipts([(1, 1, 100), (1, 1, 200), (2, 60, 400)])
    retention, activity, repeat = cohort_tables(receipts, 1, 84)
    assert (
        retention.query("cohort_period == 1 and age_period == 1")[
            "retention_rate"
        ].item()
        == 0
    )
    assert activity.iloc[1]["active_households"] == 0
    assert pd.isna(activity.iloc[1]["purchase_frequency"])
    assert repeat.iloc[0]["repeat_within_28d_rate"] == 1


def test_apriori_uses_all_receipts_and_directional_confidence():
    catalog = pd.DataFrame(
        {
            "product_id": [10, 20, 30, 40],
            "department": ["GROCERY", "GROCERY", "GROCERY", "KIOSK-GAS"],
            "commodity_desc": ["A", "B", "C", "FUEL"],
        }
    )
    items = pd.DataFrame(
        [(1, 10), (1, 10), (1, 20), (2, 10), (3, 30), (4, 40), (5, 40)],
        columns=["basket_id", "product_id"],
    )
    products, rules = basket_rules(
        items,
        catalog,
        5,
        max_products=2,
        min_support=0.2,
        min_confidence=0.5,
        min_lift=1,
    )
    assert products["product_id"].tolist() == [10, 20]
    rules = rules.set_index("antecedent_product_id")
    assert rules.loc[10, "pair_baskets"] == 1
    assert rules.loc[10, "support"] == 0.2
    assert rules.loc[10, "confidence"] == 0.5
    assert rules.loc[20, "confidence"] == 1.0
    assert rules.loc[20, "lift"] == 2.5
    assert rules["recommendation_rank"].eq(1).all()


def _campaign_fixture() -> tuple[pd.DataFrame, ...]:
    receipts = _receipts(
        [
            (1, 2, 400),
            (1, 30, 200),
            (2, 30, 700),
            (1, 33, 600),
            (1, 60, 800),
            (1, 61, 900),
        ]
    )
    descriptions = pd.DataFrame(
        [(1, "TypeB", 30, 32), (2, "TypeA", 60, 80)],
        columns=["campaign", "description", "start_day", "end_day"],
    )
    assignments = pd.DataFrame(
        [(1, "TypeB", 1), (1, "TypeB", 2), (1, "TypeB", 3), (2, "TypeA", 1)],
        columns=["campaign", "description", "household_key"],
    )
    catalog = pd.DataFrame(
        [(1, "001", 10), (1, "001", 20), (2, "002", 10)],
        columns=["campaign", "coupon_upc", "product_id"],
    )
    redemptions = pd.DataFrame(
        [(1, 1, "001", 30), (1, 1, "001", 33), (2, 1, "002", 75)],
        columns=["campaign", "household_key", "coupon_upc", "day"],
    )
    return receipts, descriptions, assignments, catalog, redemptions


def test_campaign_reconciles_coupon_keys_and_only_pairs_complete_windows():
    tables, audit = campaign_tables(*_campaign_fixture(), 1, 70)
    assert audit["redemption_records"] == 3
    assert audit["redemptions_outside_campaign"] == 1
    assert audit["redemptions_outside_purchase_coverage"] == 1
    summary = tables["campaign_summary"].set_index("campaign")
    assert summary.loc[1, "observed_redeemer_share"] == pytest.approx(1 / 3)
    assert summary.loc[1, "catalog_codes"] == 1
    assert summary.loc[1, "other_campaign_households"] == 1
    assert bool(summary.loc[1, "paired_comparison_complete"])
    assert not bool(summary.loc[2, "paired_comparison_complete"])
    windows = tables["campaign_windows"].set_index(
        ["campaign", "phase", "prior_activity"]
    )
    assert windows.loc[(1, "before", "all"), "revenue_cents"] == 400
    assert windows.loc[(1, "after", "all"), "revenue_cents"] == 1400
    assert windows.loc[(1, "after", "all"), "return_rate_among_prior_buyers"] == 1
    assert windows.loc[(1, "during", "no_prior_purchase"), "revenue_cents"] == 700
    assert windows.loc[(2, "during", "all"), "observed_days"] == 11
    assert pd.isna(windows.loc[(2, "during", "all"), "repeat_household_rate"])
    paired = tables["campaign_paired_changes"].set_index("metric")
    assert paired["campaign"].eq(1).all()
    assert paired.loc["revenue_usd_per_household", "mean_change"] == pytest.approx(
        10 / 3
    )
    assert paired.loc["repeat_household_rate", "mean_change"] == pytest.approx(1 / 3)


def test_campaign_rejects_unlinked_redemptions():
    receipts, descriptions, assignments, catalog, redemptions = _campaign_fixture()
    redemptions.loc[0, "household_key"] = 99
    with pytest.raises(ValueError, match="no catalog entry or household assignment"):
        campaign_tables(
            receipts, descriptions, assignments, catalog, redemptions, 1, 70
        )
