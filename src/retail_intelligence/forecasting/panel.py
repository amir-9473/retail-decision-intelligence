"""Build the observed-sales panel and select products using the first training window."""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from retail_intelligence.analytics.metrics import read_transactions

EXCLUDED_DEPARTMENTS = ("KIOSK-GAS", "MISC SALES TRAN", "COUP/STR & MFG")
EXCLUDED_COMMODITIES = (
    "FUEL",
    "COUPON/MISC ITEMS",
    "COUPONS/STORE & MFG",
    "NO COMMODITY DESCRIPTION",
)
PANEL_COLUMNS = [
    "sales_quantity",
    "paid_price",
    "discount_rate",
    "promotion_store_count",
    "display_share",
    "mailer_share",
]
CATEGORY_COLUMNS = ["product_code", "department_code", "commodity_code"]


@dataclass(frozen=True)
class ForecastConfig:
    start_week: int = 21
    horizon: int = 4
    seasonal_period: int = 52
    minimum_week_coverage: float = 0.90
    max_products: int = 60
    sarima_products: int = 5
    threads: int = 2
    seed: int = 42


def evaluation_origins(
    first_week: int, last_week: int, config: ForecastConfig
) -> list[int]:
    """Set three adjacent validation origins and a fourth independent holdout origin."""
    if config.horizon < 1 or config.seasonal_period <= config.horizon:
        raise ValueError(
            "The seasonal period must exceed the positive forecast horizon"
        )
    origins = [last_week - offset * config.horizon for offset in (4, 3, 2, 1)]
    if origins[0] - first_week + 1 <= config.seasonal_period + 3:
        raise ValueError(
            "The first training window is too short for the seasonal comparison"
        )
    return origins


def _week_bounds(transactions: pd.DataFrame, start_week: int) -> tuple[int, list[int]]:
    coverage = transactions.groupby("week_no")["day"].agg(
        first="min", last="max", days="nunique"
    )
    complete = coverage["days"].eq(7) & (coverage["last"] - coverage["first"]).eq(6)
    incomplete = [int(week) for week in coverage.index[~complete]]
    if not complete.any():
        raise ValueError("No complete seven-day source week exists")
    last_week = int(coverage.index[complete].max())
    weeks = list(range(start_week, last_week + 1))
    if not weeks or not complete.reindex(weeks, fill_value=False).all():
        raise ValueError(
            "The chosen model window must contain consecutive complete source weeks"
        )
    last_days = coverage.loc[weeks, "last"]
    if not last_days.diff().iloc[1:].eq(7).all():
        raise ValueError("Source week dates are not consecutive in the model window")
    return last_week, incomplete


def select_products(
    sales: pd.DataFrame,
    catalog: pd.DataFrame,
    first_origin: int,
    config: ForecastConfig,
) -> tuple[pd.DataFrame, dict]:
    """Freeze a dense merchandise cohort and rank by training-only retailer revenue."""
    if not 0 < config.minimum_week_coverage <= 1 or config.max_products < 1:
        raise ValueError(
            "Product coverage must be in (0, 1] and max_products must be positive"
        )
    merchandise = catalog.loc[
        catalog["department"].notna()
        & ~catalog["department"].isin(EXCLUDED_DEPARTMENTS)
        & catalog["commodity_desc"].notna()
        & ~catalog["commodity_desc"].isin(EXCLUDED_COMMODITIES)
    ]
    history = sales.loc[
        sales["week_no"].between(config.start_week, first_origin)
        & sales["sales_quantity"].gt(0)
        & sales["product_id"].isin(merchandise["product_id"])
    ]
    observed = history.groupby("product_id").agg(
        observed_weeks=("week_no", "nunique"),
        observed_days=("day", "nunique"),
        sales_revenue_cents=("sales_revenue_cents", "sum"),
    )
    total_weeks = first_origin - config.start_week + 1
    observed["week_coverage"] = observed["observed_weeks"] / total_weeks
    observed["day_coverage"] = observed["observed_days"] / (7 * total_weeks)
    eligible = observed.loc[
        observed["week_coverage"].ge(config.minimum_week_coverage)
    ].reset_index()
    if eligible.empty:
        raise ValueError(
            "No product met the coverage threshold in the first training window"
        )
    selected = eligible.sort_values(
        ["sales_revenue_cents", "product_id"], ascending=[False, True]
    ).head(config.max_products)
    cohort = selected.merge(merchandise, on="product_id", validate="one_to_one")
    for column, code in zip(
        ["product_id", "department", "commodity_desc"], CATEGORY_COLUMNS, strict=True
    ):
        mapping = {
            value: index for index, value in enumerate(sorted(cohort[column].unique()))
        }
        cohort[code] = cohort[column].map(mapping).astype("int32")
    return cohort, {
        "selection_end_week": first_origin,
        "merchandise_products_observed": len(observed),
        "products_meeting_coverage": len(eligible),
        "eligible_median_week_coverage": float(eligible["week_coverage"].median()),
        "eligible_median_day_coverage": float(eligible["day_coverage"].median()),
    }


def _promotion_history(
    snapshot: Path, product_ids: list[int], start: int, end: int
) -> pd.DataFrame:
    records = pq.read_table(
        snapshot / "causal_data.parquet",
        columns=["product_id", "store_id", "week_no", "display", "mailer"],
        filters=[
            ("product_id", "in", product_ids),
            ("week_no", ">=", start),
            ("week_no", "<=", end),
        ],
    ).to_pandas()
    by_store = records.assign(
        display=records["display"].ne("0"), mailer=records["mailer"].ne("0")
    )
    by_store = by_store.groupby(["product_id", "week_no", "store_id"])[
        ["display", "mailer"]
    ].any()
    return by_store.groupby(level=["product_id", "week_no"]).agg(
        promotion_store_count=("display", "size"),
        display_share=("display", "mean"),
        mailer_share=("mailer", "mean"),
    )


def build_panel(
    snapshot: Path, config: ForecastConfig
) -> tuple[pd.DataFrame, pd.DataFrame, list[int], dict]:
    """Preserve unobserved product weeks as NaN and attach historical price and promotions."""
    transactions = read_transactions(snapshot)
    last_week, incomplete_weeks = _week_bounds(transactions, config.start_week)
    origins = evaluation_origins(config.start_week, last_week, config)
    catalog = pd.read_parquet(
        snapshot / "product.parquet",
        columns=["product_id", "department", "commodity_desc"],
    )
    cohort, coverage = select_products(transactions, catalog, origins[0], config)
    product_ids = cohort["product_id"].tolist()
    positive = transactions.loc[
        transactions["product_id"].isin(product_ids)
        & transactions["week_no"].between(config.start_week, last_week)
        & transactions["sales_quantity"].gt(0)
    ]
    weekly = positive.groupby(["product_id", "week_no"])[
        ["sales_quantity", "customer_paid_cents", "regular_shelf_cents"]
    ].sum()
    weekly["paid_price"] = (
        weekly["customer_paid_cents"] / weekly["sales_quantity"] / 100
    )
    weekly["discount_rate"] = (
        weekly["regular_shelf_cents"] - weekly["customer_paid_cents"]
    ) / weekly["regular_shelf_cents"].where(weekly["regular_shelf_cents"].gt(0))
    promotions = _promotion_history(snapshot, product_ids, config.start_week, last_week)
    grid = pd.MultiIndex.from_product(
        [product_ids, range(config.start_week, last_week + 1)],
        names=["product_id", "week_no"],
    )
    panel = (
        weekly[["sales_quantity", "paid_price", "discount_rate"]]
        .join(promotions, how="outer")
        .reindex(grid)
    )
    panel = (
        panel[PANEL_COLUMNS]
        .reset_index()
        .merge(
            cohort[["product_id", *CATEGORY_COLUMNS]],
            on="product_id",
            validate="many_to_one",
        )
    )
    coverage.update(
        {
            "first_model_week": config.start_week,
            "last_complete_week": last_week,
            "incomplete_source_weeks": incomplete_weeks,
            "products_selected": len(cohort),
            "model_panel_rows": len(panel),
            "missing_product_weeks": int(panel["sales_quantity"].isna().sum()),
        }
    )
    return panel, cohort, origins, coverage
