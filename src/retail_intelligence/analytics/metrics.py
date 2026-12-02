"""Reproducible retail KPIs at basket and relative-period grain."""

from pathlib import Path

import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from retail_intelligence.data.prepare import MONEY_COLUMNS

PERIOD_DAYS = {"all": None, "day": 1, "week": 7, "period_28d": 28}
SUM_COLUMNS = [
    "sales_revenue_cents",
    "customer_paid_cents",
    "regular_shelf_cents",
    "retailer_discount_cents",
    "coupon_discount_cents",
    "sales_quantity",
    "lines",
]
RATIO_COLUMNS = [
    "average_order_value_cents",
    "average_basket_size",
    "average_raw_quantity_per_basket",
    "repeat_purchase_rate",
    "discount_rate",
    "purchase_frequency",
    "sales_growth",
]


def read_transactions(snapshot: Path) -> pd.DataFrame:
    """Project required columns and express source money as signed integer cents."""
    base = [
        "basket_id",
        "household_key",
        "day",
        "week_no",
        "product_id",
        "store_id",
        "quantity",
    ]
    table = pq.read_table(
        snapshot / "transaction_data.parquet", columns=[*base, *MONEY_COLUMNS]
    )
    lines = (
        table.select(base).to_pandas().rename(columns={"quantity": "sales_quantity"})
    )
    cents = {
        column: pc.cast(pc.multiply(table[column], 100), "int64").to_numpy()
        for column in MONEY_COLUMNS
    }
    lines["sales_revenue_cents"] = cents["sales_value"]
    lines["coupon_discount_cents"] = -cents["coupon_disc"]
    lines["retailer_discount_cents"] = (
        -cents["retail_disc"] - cents["coupon_match_disc"]
    )
    lines["regular_shelf_cents"] = (
        lines["sales_revenue_cents"] + lines["retailer_discount_cents"]
    )
    lines["customer_paid_cents"] = (
        lines["sales_revenue_cents"] - lines["coupon_discount_cents"]
    )
    return lines


def basket_totals(lines: pd.DataFrame) -> pd.DataFrame:
    """Collapse receipt lines and enforce consistent basket metadata."""
    keys = ["basket_id", "household_key", "day", "week_no", "store_id"]
    groups = lines.groupby(keys, sort=False, observed=True)
    baskets = groups[SUM_COLUMNS[:-1]].sum().assign(lines=groups.size()).reset_index()
    if not baskets["basket_id"].is_unique:
        raise ValueError("A basket_id has inconsistent household, store, day or week")
    return baskets


def eligible_purchases(
    lines: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Keep positive-net receipts containing at least one positive-quantity line."""
    baskets = basket_totals(lines)
    positive = lines.loc[
        lines["sales_quantity"].gt(0),
        ["basket_id", "household_key", "day", "product_id"],
    ]
    purchases = baskets.loc[
        baskets["sales_revenue_cents"].gt(0)
        & baskets["basket_id"].isin(positive["basket_id"])
    ].copy()
    items = positive.loc[positive["basket_id"].isin(purchases["basket_id"])]
    return (
        purchases,
        items,
        {
            "all_baskets": len(baskets),
            "eligible_purchases": len(purchases),
            "eligible_households": int(purchases["household_key"].nunique()),
        },
    )


def _ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    return numerator.div(denominator.where(denominator.gt(0)))


def retail_kpis(baskets: pd.DataFrame) -> pd.DataFrame:
    """Compute the eight business KPIs for the full snapshot and each observed period."""
    if baskets.empty:
        raise ValueError("Retail analytics requires at least one observed basket")
    periods = {
        "all": 0,
        "day": baskets["day"],
        "week": baskets["week_no"],
        "period_28d": (baskets["day"] - 1) // 28 + 1,
    }
    frames = []
    for grain, group_key in periods.items():
        scoped = baskets.assign(period=group_key)
        by_period = scoped.groupby("period", sort=True, observed=True)
        by_household = scoped.groupby(
            ["period", "household_key"], sort=False, observed=True
        ).size()
        summary = (
            by_period[SUM_COLUMNS]
            .sum()
            .join(
                by_period.agg(
                    first_day=("day", "min"),
                    last_day=("day", "max"),
                    days_observed=("day", "nunique"),
                    baskets=("basket_id", "size"),
                )
            )
        )
        household_counts = by_household.groupby(level="period", observed=True)
        summary["active_households"] = household_counts.size()
        summary["repeat_households"] = (
            by_household.ge(2).groupby(level="period", observed=True).sum()
        )
        expected = PERIOD_DAYS[grain]
        summary["complete"] = (
            True
            if expected is None
            else (
                summary["days_observed"].eq(expected)
                & (summary["last_day"] - summary["first_day"] + 1).eq(expected)
            )
        )
        summary["average_order_value_cents"] = _ratio(
            summary["sales_revenue_cents"], summary["baskets"]
        )
        summary["average_basket_size"] = _ratio(summary["lines"], summary["baskets"])
        summary["average_raw_quantity_per_basket"] = _ratio(
            summary["sales_quantity"], summary["baskets"]
        )
        summary["repeat_purchase_rate"] = _ratio(
            summary["repeat_households"], summary["active_households"]
        )
        summary["discount_rate"] = _ratio(
            summary["regular_shelf_cents"] - summary["customer_paid_cents"],
            summary["regular_shelf_cents"],
        )
        summary["purchase_frequency"] = _ratio(
            summary["baskets"], summary["active_households"]
        )

        previous_sales = summary["sales_revenue_cents"].shift()
        consecutive = summary.index.to_series().diff().eq(1)
        adjacent_days = summary["first_day"].eq(summary["last_day"].shift() + 1)
        comparable = (
            summary["complete"]
            & summary["complete"].shift(fill_value=False)
            & consecutive
            & adjacent_days
        )
        summary["sales_growth"] = (
            _ratio(summary["sales_revenue_cents"], previous_sales) - 1
        ).where(comparable)
        frames.append(summary.reset_index().assign(grain=grain))
    return pd.concat(frames, ignore_index=True)
