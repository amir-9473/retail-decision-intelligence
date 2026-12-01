import pandas as pd
import pytest

from retail_intelligence.analytics.explore import (
    pareto_abc,
    sales_breakdowns,
    sales_patterns,
    weekly_prices,
)
from retail_intelligence.analytics.metrics import basket_totals, retail_kpis
from retail_intelligence.analytics.postgres import reconcile_kpis


def _line(day: int, revenue: int, *, quantity: int = 2, household: int = 1) -> dict:
    return {
        "day": day,
        "week_no": (day - 1) // 7 + 1,
        "basket_id": 30_000_000_000 + day,
        "household_key": household,
        "store_id": 3,
        "product_id": 101,
        "sales_quantity": quantity,
        "sales_revenue_cents": revenue,
        "customer_paid_cents": revenue - 25,
        "regular_shelf_cents": revenue + 100,
        "retailer_discount_cents": 100,
        "coupon_discount_cents": 25,
    }


def test_kpis_use_basket_grain_and_only_comparable_growth() -> None:
    rows = [
        _line(
            day,
            1000 if day <= 28 else 1200 if day <= 56 else 900,
            household=1 if day < 62 else 2,
        )
        for day in range(1, 63)
    ]
    rows.append(_line(62, 500, household=2))
    kpis = retail_kpis(basket_totals(pd.DataFrame(rows)))
    overall = kpis.loc[kpis["grain"].eq("all")].iloc[0]
    assert overall["sales_revenue_cents"] == 67500
    assert overall["baskets"] == 62
    assert overall["average_order_value_cents"] == pytest.approx(67500 / 62)
    assert overall["average_basket_size"] == pytest.approx(63 / 62)
    assert overall["repeat_purchase_rate"] == 0.5
    assert overall["purchase_frequency"] == 31
    assert overall["discount_rate"] == pytest.approx((125 * 63) / (67500 + 100 * 63))
    relative_month = kpis.loc[kpis["grain"].eq("period_28d")].set_index("period")
    assert relative_month["complete"].tolist() == [True, True, False]
    assert relative_month.loc[2, "sales_growth"] == pytest.approx(0.2)
    assert pd.isna(relative_month.loc[3, "sales_growth"])


def test_growth_remains_missing_for_zero_base_and_gaps() -> None:
    rows = [_line(1, 0), _line(2, 200), _line(4, 400)]
    kpis = retail_kpis(basket_totals(pd.DataFrame(rows)))
    assert kpis.loc[kpis["grain"].eq("day"), "sales_growth"].isna().all()
    assert reconcile_kpis(kpis, kpis.sample(frac=1, random_state=7)) == len(kpis)
    changed = kpis.assign(sales_revenue_cents=kpis["sales_revenue_cents"] + 1)
    with pytest.raises(AssertionError, match="sales_revenue_cents"):
        reconcile_kpis(kpis, changed)


def test_basket_metadata_disagreement_is_rejected() -> None:
    rows = [_line(1, 500), _line(1, 500, household=2)]
    with pytest.raises(ValueError, match="inconsistent household"):
        basket_totals(pd.DataFrame(rows))


def test_abc_keeps_crossing_items_and_excludes_nonpositive_sales() -> None:
    products = pd.DataFrame(
        {"product_id": [1, 2, 3, 4, 5, 6], "sales_revenue_cents": [79, 12, 5, 4, 0, -5]}
    )
    ranked = pareto_abc(products)
    assert ranked["abc_class"].tolist() == [
        "A",
        "A",
        "B",
        "C",
        "unclassified",
        "unclassified",
    ]
    assert ranked.loc[3, "cumulative_revenue_share"] == 1
    assert ranked.loc[4:, "cumulative_revenue_share"].isna().all()


def test_anomaly_uses_only_prior_eight_complete_weeks() -> None:
    rows = [
        _line(day, 5000 if (day - 1) // 7 == 8 else 1000 + ((day - 1) // 7 % 4) * 100)
        for day in range(1, 67)
    ]
    baskets = basket_totals(pd.DataFrame(rows))
    _, anomalies, _ = sales_patterns(baskets, retail_kpis(baskets))
    weekly = anomalies.set_index("period")
    assert pd.isna(weekly.loc[8, "modified_z"])
    assert weekly.loc[9, "is_anomaly"]
    assert weekly.loc[9, "baseline_revenue_cents"] == 8050
    assert pd.isna(weekly.loc[10, "modified_z"])


def test_price_is_quantity_weighted_with_nonpositive_quantities_excluded() -> None:
    lines = pd.DataFrame(
        [
            _line(1, 225, quantity=1),
            _line(2, 325, quantity=3),
            _line(3, 1000, quantity=0),
        ]
    )
    baskets = basket_totals(lines)
    catalog = pd.DataFrame(
        {
            "product_id": [101],
            "department": ["GROCERY"],
            "commodity_desc": ["FOOD"],
            "sub_commodity_desc": ["DRY"],
        }
    )
    products = sales_breakdowns(lines, baskets, catalog)["products"]
    prices = weekly_prices(lines, products, retail_kpis(baskets))
    assert prices["paid_price_usd"].tolist() == [1.25]
