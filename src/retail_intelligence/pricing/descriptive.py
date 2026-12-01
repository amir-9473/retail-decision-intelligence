"""Summarize price paths, indices, promotions and consecutive observed price changes."""

import numpy as np
import pandas as pd

from retail_intelligence.pricing.panel import MONEY, PRICE_COL, unit_prices

PRICE_CHANGE_THRESHOLD = 0.03


def _weighted_summary(panel: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    groups = panel.groupby(keys, observed=True)
    values = (
        groups[["sales_quantity", *MONEY]]
        .sum()
        .assign(store_weeks=groups.size())
        .reset_index()
    )
    return unit_prices(values)


def descriptive_tables(panel: pd.DataFrame) -> dict[str, pd.DataFrame]:
    weekly = _weighted_summary(panel, ["product_id", "week_no"])
    indexed = panel.loc[panel["shelf_price_index"].notna()].assign(
        weighted_index=lambda x: x["sales_quantity"] * x["shelf_price_index"]
    )
    indexed = indexed.groupby(["product_id", "week_no"])[
        ["weighted_index", "sales_quantity"]
    ].sum()
    weekly = weekly.join(
        (indexed["weighted_index"] / indexed["sales_quantity"]).rename(
            "shelf_price_index"
        ),
        on=["product_id", "week_no"],
    )
    promotions = _weighted_summary(panel, ["product_id", "promotion_state"])
    correlations = [
        {
            "product_id": int(product),
            **{
                f"{column}_quantity_correlation": frame[column].corr(
                    frame["sales_quantity"]
                )
                for column in (PRICE_COL, "customer_price", "shelf_price")
                if frame[column].nunique() > 1 and frame["sales_quantity"].nunique() > 1
            },
        }
        for product, frame in panel.groupby("product_id")
    ]
    observed = panel.sort_values(["product_id", "store_id", "week_no"])
    history = observed.groupby(["product_id", "store_id"])
    adjacent = history["week_no"].diff().eq(1)
    price_change = observed[PRICE_COL] / history[PRICE_COL].shift() - 1
    quantity_change = observed["sales_quantity"] / history["sales_quantity"].shift() - 1
    shifts = observed.loc[adjacent, ["product_id"]].assign(
        price_change=price_change.loc[adjacent],
        quantity_change=quantity_change.loc[adjacent],
    )
    shifts["price_direction"] = np.select(
        [
            shifts["price_change"].le(-PRICE_CHANGE_THRESHOLD),
            shifts["price_change"].ge(PRICE_CHANGE_THRESHOLD),
        ],
        ["cut", "raise"],
        default="stable",
    )
    response = (
        shifts.groupby(["product_id", "price_direction"])
        .agg(
            adjacent_observations=("price_change", "size"),
            median_price_change=("price_change", "median"),
            median_quantity_change=("quantity_change", "median"),
        )
        .reset_index()
    )
    return {
        "weekly_prices": weekly,
        "promotion_summary": promotions,
        "price_correlations": pd.DataFrame(correlations),
        "price_response": response,
    }
