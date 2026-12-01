"""Construct comparable product-store-week observations from receipt lines."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from retail_intelligence.analytics.metrics import read_transactions
from retail_intelligence.analytics.promotion import store_week_promotions
from retail_intelligence.forecasting.panel import (
    EXCLUDED_COMMODITIES,
    EXCLUDED_DEPARTMENTS,
)

PRICE_COL = "retailer_price"
KEYS = ["product_id", "store_id", "week_no"]
MONEY = ["sales_revenue_cents", "customer_paid_cents", "regular_shelf_cents"]


@dataclass(frozen=True)
class PricingConfig:
    start_week: int = 21
    screen_products: int = 80
    max_products: int = 12
    max_stores_per_product: int = 16
    min_store_weeks: int = 30
    min_product_weeks: int = 52
    min_stores: int = 8
    min_observations: int = 250
    min_price_levels: int = 8
    min_p90_p10_spread: float = 0.08


def unit_prices(frame: pd.DataFrame) -> pd.DataFrame:
    """Use sums of money divided by summed positive quantities for each unit price."""
    quantity = frame["sales_quantity"].where(frame["sales_quantity"].gt(0))
    shelf = frame["regular_shelf_cents"].where(frame["regular_shelf_cents"].gt(0))
    return frame.assign(
        retailer_price=frame["sales_revenue_cents"] / quantity / 100,
        customer_price=frame["customer_paid_cents"] / quantity / 100,
        shelf_price=shelf / quantity / 100,
        discount_rate=(shelf - frame["customer_paid_cents"]) / shelf,
    )


def screen_panel(
    transactions: pd.DataFrame, catalog: pd.DataFrame, config: PricingConfig
) -> tuple[pd.DataFrame, pd.DataFrame, list[int]]:
    """Rank and screen before fitting any elasticity to avoid sign-based selection."""
    if not 1 <= config.max_products <= config.screen_products:
        raise ValueError("max_products must be between 1 and screen_products")
    coverage = transactions.groupby("week_no")["day"].agg(
        first="min", last="max", days="nunique"
    )
    weeks = coverage.index[
        (coverage.index >= config.start_week)
        & coverage["days"].eq(7)
        & (coverage["last"] - coverage["first"]).eq(6)
    ].tolist()
    merchandise = catalog.loc[
        catalog["department"].notna()
        & ~catalog["department"].isin(EXCLUDED_DEPARTMENTS)
        & catalog["commodity_desc"].notna()
        & ~catalog["commodity_desc"].isin(EXCLUDED_COMMODITIES)
    ]
    positive = transactions.loc[
        transactions["week_no"].isin(weeks)
        & transactions["sales_quantity"].gt(0)
        & transactions["regular_shelf_cents"].gt(0)
        & transactions["customer_paid_cents"].ge(0)
        & transactions["sales_revenue_cents"].ge(0)
        & transactions["product_id"].isin(merchandise["product_id"]),
        [*KEYS, "sales_quantity", *MONEY],
    ]
    ranked = (
        positive.groupby("product_id")["sales_revenue_cents"]
        .sum()
        .reset_index()
        .sort_values(["sales_revenue_cents", "product_id"], ascending=[False, True])
        .head(config.screen_products)
        .rename(columns={"sales_revenue_cents": "market_revenue_cents"})
    )
    observed = (
        positive.loc[positive["product_id"].isin(ranked["product_id"])]
        .groupby(KEYS)[["sales_quantity", *MONEY]]
        .sum()
        .reset_index()
    )
    panel = unit_prices(observed)
    panel = panel.loc[panel[PRICE_COL].gt(0)]
    eligible_stores = (
        panel.groupby(["product_id", "store_id"])
        .agg(
            recorded_weeks=("week_no", "size"),
            store_revenue=("sales_revenue_cents", "sum"),
        )
        .reset_index()
    )
    core = (
        eligible_stores.loc[
            eligible_stores["recorded_weeks"].ge(config.min_store_weeks)
        ]
        .sort_values(
            ["product_id", "store_revenue", "store_id"], ascending=[True, False, True]
        )
        .groupby("product_id", sort=False)
        .head(config.max_stores_per_product)
    )
    panel = panel.merge(
        core[["product_id", "store_id"]],
        on=["product_id", "store_id"],
        validate="many_to_one",
    )
    panel["price_rounded_cents"] = (panel[PRICE_COL] * 100).round()
    support = panel.groupby("product_id").agg(
        observations=("week_no", "size"),
        weeks=("week_no", "nunique"),
        stores=("store_id", "nunique"),
        price_levels=("price_rounded_cents", "nunique"),
        price_p10=(PRICE_COL, lambda values: values.quantile(0.10)),
        price_p90=(PRICE_COL, lambda values: values.quantile(0.90)),
    )
    diagnostics = ranked.merge(
        support, on="product_id", how="left", validate="one_to_one"
    )
    count_columns = ["observations", "weeks", "stores", "price_levels"]
    diagnostics[count_columns] = diagnostics[count_columns].fillna(0).astype("int64")
    diagnostics["p90_p10_spread"] = (
        diagnostics["price_p90"] / diagnostics["price_p10"] - 1
    )
    diagnostics["meets_data_support"] = (
        diagnostics["observations"].ge(config.min_observations)
        & diagnostics["weeks"].ge(config.min_product_weeks)
        & diagnostics["stores"].ge(config.min_stores)
        & diagnostics["price_levels"].ge(config.min_price_levels)
        & diagnostics["p90_p10_spread"].ge(config.min_p90_p10_spread)
    )
    selected = diagnostics.loc[diagnostics["meets_data_support"], "product_id"].head(
        config.max_products
    )
    diagnostics["selected"] = diagnostics["product_id"].isin(selected)
    if selected.empty:
        raise ValueError(
            "No candidate product met the predeclared price and store coverage thresholds"
        )
    diagnostics = diagnostics.merge(merchandise, on="product_id", validate="one_to_one")
    return (
        panel.loc[panel["product_id"].isin(selected)].drop(
            columns="price_rounded_cents"
        ),
        diagnostics,
        weeks,
    )


def build_pricing_panel(
    snapshot: Path, config: PricingConfig
) -> tuple[pd.DataFrame, pd.DataFrame, list[int]]:
    transactions = read_transactions(snapshot)
    product = pd.read_parquet(
        snapshot / "product.parquet",
        columns=["product_id", "department", "commodity_desc"],
    )
    panel, diagnostics, weeks = screen_panel(transactions, product, config)
    promotions = store_week_promotions(
        snapshot, panel["product_id"].unique().tolist(), min(weeks), max(weeks)
    )
    panel = panel.merge(
        promotions.reset_index(),
        on=KEYS,
        validate="one_to_one",
        how="left",
        indicator="promotion_join",
    )
    known = panel["promotion_join"].eq("both")
    displayed, mailed = panel["display"].eq(True), panel["mailer"].eq(True)
    panel["promotion_state"] = np.select(
        [~known, displayed & mailed, displayed, mailed],
        ["unknown", "display_and_mailer", "display_only", "mailer_only"],
        default="recorded_neither",
    )
    panel = panel.drop(columns=["promotion_join", "display", "mailer"])
    index_keys = ["product_id", "store_id"]
    early = panel.loc[
        panel["week_no"].between(config.start_week, config.start_week + 11)
    ]
    grouped = early.groupby(index_keys)
    reference = (
        grouped["regular_shelf_cents"].sum() / grouped["sales_quantity"].sum() / 100
    ).where(grouped.size().ge(4))
    panel = panel.join(
        reference.rename("reference_shelf_price"), on=index_keys, validate="many_to_one"
    )
    panel["shelf_price_index"] = (
        100 * panel["shelf_price"] / panel["reference_shelf_price"]
    )
    return panel.sort_values(KEYS).reset_index(drop=True), diagnostics, weeks
