"""Build synthetic analytical artifacts for local demo and software checks."""

import argparse
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from retail_intelligence.api.artifacts import REQUIRED_TABLES
from retail_intelligence.data.contract import OUTPUT_SCHEMAS
from retail_intelligence.data.prepare import SNAPSHOT_FORMAT

SNAPSHOT = "a" * 64
RUN = "1" * 32


def write_rows(
    path: Path, records: list[dict], schema: pa.Schema | None = None
) -> None:
    pq.write_table(pa.Table.from_pylist(records, schema=schema), path)


def write_fixture(tmp_path: Path) -> tuple[Path, Path, dict]:
    data = tmp_path / "processed"
    snapshot = data / SNAPSHOT
    snapshot.mkdir(parents=True)
    products = [
        {
            "product_id": 101,
            "manufacturer": 8,
            "brand": "National",
            "department": "GROCERY",
            "commodity_desc": "SNACK [NUTS]",
            "sub_commodity_desc": None,
            "curr_size_of_product": None,
        },
        {
            "product_id": 201,
            "manufacturer": 7,
            "brand": "Private",
            "department": "GROCERY",
            "commodity_desc": "BREAD",
            "sub_commodity_desc": "ROLL",
            "curr_size_of_product": None,
        },
    ]
    for table, schema in OUTPUT_SCHEMAS.items():
        write_rows(
            snapshot / f"{table}.parquet",
            products if table == "product" else [],
            schema,
        )
    (snapshot / "manifest.json").write_text(
        json.dumps(
            {
                "format": SNAPSHOT_FORMAT,
                "snapshot_id": SNAPSHOT,
                "tables": {
                    name: {"parquet_rows": 2 if name == "product" else 0}
                    for name in OUTPUT_SCHEMAS
                },
            }
        ),
        encoding="utf-8",
    )

    root = tmp_path / "artifacts"
    metadata = {
        "retail": {"products_in_catalog": 2, "products_with_observed_sales_lines": 1},
        "forecasting": {
            "selected_model": "lightgbm",
            "forecast_target": "observed weekly quantity",
        },
        "pricing": {"price_basis": "retailer_receipts_per_unit"},
        "customers": {
            "configuration": {"inactivity_days": 60, "revenue_days": 90},
            "latest_cutoff": 711,
            "churn": {"selected_model": "logistic"},
            "revenue": {"selected_model": "ridge"},
        },
        "growth": {},
    }
    runs = {}
    for domain, tables in REQUIRED_TABLES.items():
        run = root / domain / SNAPSHOT / ("parquet" if domain == "retail" else RUN)
        run.mkdir(parents=True)
        runs[domain] = run
        (run / "summary.json").write_text(
            json.dumps({"snapshot_id": SNAPSHOT, **metadata[domain]}), encoding="utf-8"
        )
        for table in tables:
            write_rows(run / f"{table}.parquet", [])

    retail = runs["retail"]
    kpi = {
        "first_day": 1,
        "last_day": 711,
        "days_observed": 711,
        "complete": True,
        "sales_revenue_cents": 2500,
        "customer_paid_cents": 2100,
        "regular_shelf_cents": 3000,
        "retailer_discount_cents": 500,
        "coupon_discount_cents": 400,
        "sales_quantity": 20,
        "lines": 3,
        "baskets": 2,
        "active_households": 1,
        "repeat_households": 1,
        "average_order_value_cents": 1250.0,
        "average_basket_size": 1.5,
        "repeat_purchase_rate": 1.0,
        "discount_rate": 0.3,
        "purchase_frequency": 2.0,
        "sales_growth": None,
    }
    write_rows(
        retail / "kpis.parquet",
        [
            {**kpi, "grain": "all", "period": 0},
            {**kpi, "grain": "week", "period": 1},
            {**kpi, "grain": "week", "period": 2, "sales_growth": 0.05},
        ],
    )
    write_rows(
        retail / "categories.parquet",
        [
            {
                "department": "GROCERY",
                "commodity_desc": "SNACK",
                "sales_revenue_cents": 2500,
                "sales_quantity": 20,
            },
        ],
    )
    forecast = runs["forecasting"]
    write_rows(forecast / "cohort.parquet", [{"product_id": 101}])
    write_rows(
        forecast / "forecasts.parquet",
        [
            {
                "product_id": 101,
                "origin_week": 12,
                "target_week": 13,
                "horizon": 1,
                "model": "lightgbm",
                "prediction": 5.2,
                "is_selected_model": True,
                "seasonal_used_fallback": False,
            },
        ],
    )
    write_rows(
        forecast / "weekly_panel.parquet",
        [
            {"product_id": 101, "week_no": 5, "sales_quantity": 4.5},
            {"product_id": 101, "week_no": 6, "sales_quantity": None},
        ],
    )
    write_rows(
        forecast / "metrics_by_product.parquet",
        [
            {
                "product_id": 101,
                "split": "holdout",
                "model": "lightgbm",
                "expected_rows": 4,
                "scored_rows": 3,
                "mae": 1.0,
                "rmse": 1.1,
                "wape": 0.25,
                "mase": None,
            }
        ],
    )
    pricing = runs["pricing"]
    write_rows(
        pricing / "screening.parquet",
        [{"product_id": 101, "selected": True}, {"product_id": 201, "selected": False}],
    )
    write_rows(
        pricing / "elasticity_profiles.parquet",
        [
            {
                "product_id": 101,
                "scenario_eligible": True,
                "reasons": [],
                "elasticity": -1.2,
                "ci_low": -1.5,
                "ci_high": -0.9,
                "support_low": 1.8,
                "support_high": 2.3,
                "reference_price": 2.0,
                "reference_quantity": 20.0,
            },
            {
                "product_id": 201,
                "scenario_eligible": False,
                "reasons": ["inadequate_support"],
                "elasticity": None,
                "ci_low": None,
                "ci_high": None,
                "support_low": None,
                "support_high": None,
                "reference_price": None,
                "reference_quantity": None,
            },
        ],
    )
    write_rows(
        pricing / "weekly_prices.parquet",
        [
            {
                "product_id": 101,
                "week_no": 5,
                "sales_quantity": 4.5,
                "sales_revenue_cents": 890,
                "store_weeks": 1,
                "retailer_price": 2.0,
                "customer_price": 2.0,
                "shelf_price": 2.30,
                "discount_rate": 0.13,
                "shelf_price_index": None,
            },
        ],
    )
    for name in ("elasticity_estimates", "promotion_summary"):
        write_rows(
            pricing / f"{name}.parquet", [], pa.schema([("product_id", pa.int32())])
        )

    growth = runs["growth"]
    write_rows(
        growth / "basket_rules.parquet",
        [],
        pa.schema(
            [
                ("lift", pa.float64()),
                ("antecedent_product_id", pa.int32()),
                ("recommendation_rank", pa.int32()),
            ]
        ),
    )
    write_rows(
        growth / "campaign_summary.parquet", [], pa.schema([("campaign", pa.int32())])
    )

    write_rows(
        runs["customers"] / "customer_scores.parquet",
        [
            {
                "household_key": 8,
                "rfm_segment": "Loyal",
                "inactivity_risk": 0.2,
                "predicted_inactive": False,
                "predicted_revenue_usd": 101.0,
                "frequency": 4,
            },
            {
                "household_key": 5,
                "rfm_segment": "Loyal",
                "inactivity_risk": 0.4,
                "predicted_inactive": True,
                "predicted_revenue_usd": 155.5,
                "frequency": 5,
            },
            {
                "household_key": 2,
                "rfm_segment": "Regular",
                "inactivity_risk": 0.5,
                "predicted_inactive": True,
                "predicted_revenue_usd": 44.0,
                "frequency": 3,
            },
        ],
    )
    return data, root, runs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_root", type=Path)
    write_fixture(parser.parse_args().output_root)


if __name__ == "__main__":
    main()
