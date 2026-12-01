"""Product, basket, store and time-series diagnostics for retail analytics."""

import pandas as pd

from retail_intelligence.analytics.metrics import SUM_COLUMNS


def _sales_by(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    groups = frame.groupby(keys, sort=True, observed=True, dropna=False)
    return groups[SUM_COLUMNS[:-1]].sum().assign(lines=groups.size()).reset_index()


def sales_breakdowns(
    lines: pd.DataFrame, baskets: pd.DataFrame, catalog: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    catalog_fields = [
        "product_id",
        "department",
        "commodity_desc",
        "sub_commodity_desc",
    ]
    products = _sales_by(lines, ["product_id"])
    products = products.merge(
        catalog[catalog_fields],
        on="product_id",
        how="left",
        validate="one_to_one",
        indicator=True,
    )
    if not products["_merge"].eq("both").all():
        raise ValueError("An observed product is absent from the product catalog")
    products = products.drop(columns="_merge")
    category = (
        products.groupby(
            ["department", "commodity_desc"], sort=True, observed=True, dropna=False
        )[SUM_COLUMNS]
        .sum()
        .reset_index()
    )
    by_store = baskets.groupby("store_id", sort=True, observed=True)
    stores = (
        by_store[SUM_COLUMNS]
        .sum()
        .join(
            by_store.agg(
                baskets=("basket_id", "size"),
                observed_days=("day", "nunique"),
                active_households=("household_key", "nunique"),
            )
        )
    )
    stores["revenue_per_observed_day_cents"] = (
        stores["sales_revenue_cents"] / stores["observed_days"]
    )
    stores["average_order_value_cents"] = (
        stores["sales_revenue_cents"] / stores["baskets"]
    )
    stores["meets_comparison_threshold"] = stores["baskets"].ge(26) & stores[
        "observed_days"
    ].ge(28)
    return {
        "products": products,
        "categories": category,
        "stores": stores.reset_index(),
    }


def pareto_abc(products: pd.DataFrame) -> pd.DataFrame:
    """Classify positive-revenue products and include the threshold-crossing item."""
    ranked = products.sort_values(
        ["sales_revenue_cents", "product_id"], ascending=[False, True]
    ).copy()
    revenue = ranked["sales_revenue_cents"].clip(lower=0)
    total = int(revenue.sum())
    if total == 0:
        return ranked.assign(
            abc_class="unclassified", cumulative_revenue_share=float("nan")
        )
    cumulative = revenue.cumsum()
    before_item = cumulative - revenue
    ranked["abc_class"] = "C"
    ranked.loc[before_item * 100 < total * 95, "abc_class"] = "B"
    ranked.loc[before_item * 100 < total * 80, "abc_class"] = "A"
    ranked.loc[revenue.eq(0), "abc_class"] = "unclassified"
    ranked["cumulative_revenue_share"] = (cumulative / total).where(revenue.gt(0))
    return ranked.reset_index(drop=True)


def basket_distribution(baskets: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, float]]:
    revenue = baskets["sales_revenue_cents"]
    labels = ["<0", "0–<10", "10–<25", "25–<50", "50–<100", "100–<200", "200+"]
    edges = [-float("inf"), 0, 1000, 2500, 5000, 10000, 20000, float("inf")]
    bins = pd.cut(revenue, edges, labels=labels, right=False)
    counts = (
        bins.value_counts(sort=False)
        .rename_axis("basket_value_usd")
        .reset_index(name="baskets")
    )
    counts["share"] = counts["baskets"] / len(baskets)
    quantiles = revenue.quantile([0.25, 0.5, 0.75, 0.9, 0.95, 0.99]) / 100
    return counts, {
        f"p{round(p * 100)}": float(value) for p, value in quantiles.items()
    }


def weekly_prices(
    lines: pd.DataFrame, products: pd.DataFrame, kpis: pd.DataFrame
) -> pd.DataFrame:
    """Describe weighted paid prices for high-revenue merchandise products."""
    selected = (
        products.loc[
            products["department"].notna()
            & ~products["department"].isin(["KIOSK-GAS", "MISC SALES TRAN"])
            & products["commodity_desc"].notna()
            & ~products["commodity_desc"].isin(
                ["FUEL", "COUPON/MISC ITEMS", "NO COMMODITY DESCRIPTION"]
            )
            & products["sales_revenue_cents"].gt(0)
        ]
        .sort_values(["sales_revenue_cents", "product_id"], ascending=[False, True])
        .head(10)
    )
    eligible = lines.loc[
        lines["product_id"].isin(selected["product_id"]) & lines["sales_quantity"].gt(0)
    ]
    prices = _sales_by(eligible, ["product_id", "week_no"])
    prices = prices.merge(
        selected[["product_id", "department", "commodity_desc"]],
        on="product_id",
        validate="many_to_one",
    )
    weeks = kpis.loc[
        kpis["grain"].eq("week"), ["period", "complete", "first_day", "last_day"]
    ]
    prices = prices.merge(
        weeks, left_on="week_no", right_on="period", validate="many_to_one"
    ).drop(columns="period")
    prices = prices.sort_values(["product_id", "week_no"])
    for total, price in (
        ("customer_paid_cents", "paid_price_usd"),
        ("regular_shelf_cents", "shelf_price_usd"),
    ):
        prices[price] = prices[total] / prices["sales_quantity"] / 100
    by_product = prices.groupby("product_id", observed=True)
    previous_paid = by_product["paid_price_usd"].shift()
    comparable = (
        prices["complete"]
        & by_product["complete"].shift(fill_value=False)
        & by_product["week_no"].diff().eq(1)
        & prices["first_day"].eq(by_product["last_day"].shift() + 1)
        & previous_paid.gt(0)
    )
    prices["paid_price_weekly_change"] = (
        prices["paid_price_usd"] / previous_paid - 1
    ).where(comparable)
    return prices


def sales_patterns(
    baskets: pd.DataFrame, kpis: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Describe relative weekday patterns and flag unusual comparable weeks."""
    weekly = kpis.loc[kpis["grain"].eq("week")].set_index("period").sort_index()
    complete = weekly.loc[weekly["complete"], ["first_day"]]
    daily = kpis.loc[kpis["grain"].eq("day"), ["period", "sales_revenue_cents"]]
    days = baskets[["day", "week_no"]].drop_duplicates()
    daily = daily.merge(days, left_on="period", right_on="day", validate="one_to_one")
    daily = daily.join(complete, on="week_no", how="inner")
    daily["relative_day_of_week"] = daily["day"] - daily["first_day"] + 1
    weekday = (
        daily.groupby("relative_day_of_week", observed=True)["sales_revenue_cents"]
        .agg(observations="size", average_daily_revenue_cents="mean")
        .reset_index()
    )

    comparable_sales = (
        weekly["sales_revenue_cents"]
        .where(weekly["complete"])
        .reindex(range(int(weekly.index.min()), int(weekly.index.max()) + 1))
    )
    weekly_start = weekly["first_day"].reindex(comparable_sales.index)
    weekly_end = weekly["last_day"].reindex(comparable_sales.index)
    history = comparable_sales.shift().rolling(8, min_periods=8)
    contiguous = weekly_start.eq(weekly_end.shift() + 1)
    has_contiguous_history = contiguous.rolling(8, min_periods=8).sum().eq(8)
    center = history.median()
    mad = history.apply(lambda window: (window - window.median()).abs().median())
    score = 0.67448975 * (comparable_sales - center) / mad.where(mad.gt(0))
    score = score.where(has_contiguous_history)
    weekly["baseline_revenue_cents"] = center.where(
        has_contiguous_history & comparable_sales.notna()
    )
    weekly["modified_z"] = score
    weekly["is_anomaly"] = score.abs().ge(3.5)

    pairs = pd.concat([comparable_sales, comparable_sales.shift(52)], axis=1).dropna()
    correlation = None
    if len(pairs) > 1 and pairs.nunique().gt(1).all():
        correlation = float(pairs.iloc[:, 0].corr(pairs.iloc[:, 1]))
    return (
        weekday,
        weekly.reset_index(),
        {"lag_52_pairs": len(pairs), "lag_52_correlation": correlation},
    )
