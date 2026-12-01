"""Define eligible purchases and construct as-of household observations."""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from retail_intelligence.analytics.metrics import basket_totals, read_transactions

RFM_FEATURES = [
    "recency_days",
    "frequency",
    "monetary_cents",
    "average_basket_cents",
    "product_diversity",
    "discounted_basket_share",
]
MODEL_FEATURES = [*RFM_FEATURES, "recent_revenue_cents"]


@dataclass(frozen=True)
class CustomerConfig:
    observation_days: int = 180
    inactivity_days: int = 60
    revenue_days: int = 90
    seed: int = 42
    threads: int = 2


def read_purchases(snapshot: Path) -> tuple[pd.DataFrame, pd.DataFrame, int, int, dict]:
    transactions = read_transactions(snapshot)
    days = transactions["day"]
    first, last = int(days.min()), int(days.max())
    if days.nunique() != last - first + 1:
        raise ValueError(
            "Every source day in the study range must have some observation to label follow-up"
        )
    baskets = basket_totals(transactions)
    positive_lines = transactions.loc[
        transactions["sales_quantity"].gt(0),
        ["basket_id", "household_key", "day", "product_id"],
    ]
    eligible = baskets["sales_revenue_cents"].gt(0) & baskets["basket_id"].isin(
        positive_lines["basket_id"]
    )
    purchases = baskets.loc[
        eligible, ["basket_id", "household_key", "day", "sales_revenue_cents"]
    ].copy()
    discounts = (
        baskets.loc[eligible, "retailer_discount_cents"]
        + baskets.loc[eligible, "coupon_discount_cents"]
    )
    purchases["discounted_basket"] = discounts.gt(0)
    items = positive_lines.loc[
        positive_lines["basket_id"].isin(purchases["basket_id"]),
        ["household_key", "day", "product_id"],
    ]
    audit = {
        "all_baskets": len(baskets),
        "eligible_purchases": len(purchases),
        "eligible_households": int(purchases["household_key"].nunique()),
    }
    return purchases, items, first, last, audit


def observation_at(
    purchases: pd.DataFrame, items: pd.DataFrame, cutoff: int, config: CustomerConfig
) -> pd.DataFrame:
    """Use only receipts from the inclusive historical window ending at cutoff."""
    first = cutoff - config.observation_days + 1
    history = purchases.loc[purchases["day"].between(first, cutoff)]
    grouped = history.groupby("household_key", sort=True)
    features = grouped.agg(
        last_purchase_day=("day", "max"),
        frequency=("basket_id", "size"),
        monetary_cents=("sales_revenue_cents", "sum"),
        discounted_basket_share=("discounted_basket", "mean"),
    )
    features["recency_days"] = cutoff - features["last_purchase_day"]
    features["average_basket_cents"] = (
        features["monetary_cents"] / features["frequency"]
    )
    diversity = (
        items.loc[items["day"].between(first, cutoff)]
        .groupby("household_key")["product_id"]
        .nunique()
    )
    features["product_diversity"] = diversity.reindex(features.index, fill_value=0)
    recent = (
        history.loc[history["day"].gt(cutoff - config.revenue_days)]
        .groupby("household_key")["sales_revenue_cents"]
        .sum()
    )
    features["recent_revenue_cents"] = recent.reindex(features.index, fill_value=0)
    return features[MODEL_FEATURES].reset_index().assign(cutoff_day=cutoff)


def labeled_observation(
    purchases: pd.DataFrame,
    items: pd.DataFrame,
    cutoff: int,
    last_day: int,
    config: CustomerConfig,
) -> pd.DataFrame:
    """Label only fully observed future windows, keeping them separate from features."""
    if cutoff + max(config.inactivity_days, config.revenue_days) > last_day:
        raise ValueError(
            "A labeled observation requires the entire follow-up window in the source"
        )
    frame = observation_at(purchases, items, cutoff, config)
    follow_up = purchases.loc[
        purchases["day"].between(cutoff + 1, cutoff + config.revenue_days)
    ]
    buyers = follow_up.loc[
        follow_up["day"].le(cutoff + config.inactivity_days), "household_key"
    ].unique()
    revenue = follow_up.groupby("household_key")["sales_revenue_cents"].sum()
    frame["inactive"] = (~frame["household_key"].isin(buyers)).astype("int8")
    frame["future_revenue_cents"] = (
        frame["household_key"].map(revenue).fillna(0).astype("int64")
    )
    return frame


def time_splits(
    first_day: int, last_day: int, config: CustomerConfig
) -> dict[str, list[int]]:
    horizon = config.revenue_days
    if not 0 < config.inactivity_days <= horizon <= config.observation_days:
        raise ValueError(
            "Inactivity and revenue windows must fit the observation design"
        )
    cutoffs = [last_day - step * horizon for step in (5, 4, 3, 2, 1)]
    if cutoffs[0] - config.observation_days + 1 < first_day:
        raise ValueError(
            "The source does not cover the historical and temporal evaluation windows"
        )
    return {
        "train": cutoffs[:2],
        "calibration": [cutoffs[2]],
        "validation": [cutoffs[3]],
        "holdout": [cutoffs[4]],
    }


def purchase_gap_summary(purchases: pd.DataFrame, cutoff: int) -> dict:
    days = purchases.loc[
        purchases["day"].between(cutoff - 120, cutoff), ["household_key", "day"]
    ]
    gaps = (
        days.drop_duplicates()
        .sort_values(["household_key", "day"])
        .groupby("household_key")["day"]
        .diff()
        .dropna()
    )
    return {
        "first_day": cutoff - 120,
        "last_day": cutoff,
        "observed_gaps": len(gaps),
        "median_days": float(gaps.median()) if len(gaps) else None,
        "p95_days": float(gaps.quantile(0.95)) if len(gaps) else None,
        "p99_days": float(gaps.quantile(0.99)) if len(gaps) else None,
        "gaps_over_60_days": int(gaps.gt(60).sum()),
        "gaps_over_90_days": int(gaps.gt(90).sum()),
    }
