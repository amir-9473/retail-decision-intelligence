"""Exercise the API with synthetic Parquet fixtures and real route handlers."""

import json
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from retail_intelligence.api.app import create_app
from retail_intelligence.api.artifacts import REQUIRED_TABLES, ArtifactStore
from retail_intelligence.data.contract import OUTPUT_SCHEMAS
from retail_intelligence.data.prepare import SNAPSHOT_FORMAT

SNAPSHOT = "a" * 64
RUN = "1" * 32
PRICE_BODY = {
    "product_id": 101,
    "current_price": "2.00",
    "minimum_price": "1.80",
    "maximum_price": "2.30",
    "unit_cost": "0.80",
    "maximum_change": "0.10",
    "minimum_margin": "0.20",
}


def _write_rows(
    path: Path, records: list[dict], schema: pa.Schema | None = None
) -> None:
    pq.write_table(pa.Table.from_pylist(records, schema=schema), path)


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path, dict]:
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
        _write_rows(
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
            _write_rows(run / f"{table}.parquet", [])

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
    _write_rows(
        retail / "kpis.parquet",
        [
            {**kpi, "grain": "all", "period": 0},
            {**kpi, "grain": "week", "period": 1},
            {**kpi, "grain": "week", "period": 2, "sales_growth": 0.05},
        ],
    )
    _write_rows(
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
    _write_rows(forecast / "cohort.parquet", [{"product_id": 101}])
    _write_rows(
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
    _write_rows(
        forecast / "weekly_panel.parquet",
        [
            {"product_id": 101, "week_no": 5, "sales_quantity": 4.5},
            {"product_id": 101, "week_no": 6, "sales_quantity": None},
        ],
    )
    _write_rows(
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
    _write_rows(
        pricing / "screening.parquet",
        [{"product_id": 101, "selected": True}, {"product_id": 201, "selected": False}],
    )
    _write_rows(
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
    _write_rows(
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
        _write_rows(
            pricing / f"{name}.parquet", [], pa.schema([("product_id", pa.int32())])
        )

    _write_rows(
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


@pytest.fixture
def client(paths):
    with TestClient(
        create_app(ArtifactStore(*paths[:2], expose_household_rows=True))
    ) as api:
        yield api


def test_health_and_openapi(client):
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["status"] == "ready"
    assert health.json()["artifacts"]["forecasting"]["run_id"] == RUN
    assert client.get("/docs").status_code == 200
    methods = client.get("/openapi.json").json()["paths"]
    expected = {
        "/health": "get",
        "/health/live": "get",
        "/products": "get",
        "/analytics/overview": "get",
        "/analytics/sales": "get",
        "/forecast/{product_id}": "get",
        "/pricing/{product_id}": "get",
        "/pricing/optimize": "post",
        "/customers/segments": "get",
        "/customers/churn": "get",
        "/customers/value": "get",
        "/growth/cohorts": "get",
        "/growth/basket-rules": "get",
        "/growth/campaigns": "get",
    }
    assert {route: set(operations) for route, operations in methods.items()} == {
        route: {method} for route, method in expected.items()
    }
    assert methods["/health"]["get"]["responses"]["503"]["content"]["application/json"][
        "schema"
    ] == {"$ref": "#/components/schemas/Health"}
    assert "422" in methods["/pricing/optimize"]["post"]["responses"]


def test_filter_and_page_products(client):
    response = client.get("/products", params={"q": "[nuts]", "limit": 1}).json()
    assert response["total"] == 1 and response["items"][0]["product_id"] == 101
    assert response["items"][0]["sub_commodity_desc"] is None
    assert (
        client.get("/products?offset=1&limit=1").json()["items"][0]["product_id"] == 201
    )
    for scope in ("forecast", "pricing"):
        response = client.get("/products", params={"scope": scope}).json()
        assert response["run_id"] == RUN
        assert [row["product_id"] for row in response["items"]] == [101]
    assert client.get("/products?limit=501").status_code == 422


def test_sales_nulls_and_ordered_bounds(client):
    assert (
        client.get("/analytics/overview").json()["overall"]["sales_revenue_cents"]
        == 2500
    )
    sales = client.get("/analytics/sales?start_period=1&end_period=1").json()["items"]
    assert len(sales) == 1 and sales[0]["sales_growth"] is None
    bad_range = client.get("/analytics/sales?start_period=5&end_period=3")
    assert bad_range.status_code == 422
    assert "start_period" in bad_range.json()["detail"][0]["msg"]


def test_forecast_unknown_and_nullable_history(client):
    result = client.get("/forecast/101").json()
    assert result["history"][1]["sales_quantity"] is None
    assert result["forecasts"][0]["is_selected_model"]
    assert result["metrics"][0]["mase"] is None
    assert result["intervals"] == [] and result["interval_method"] is None
    assert client.get("/forecast/999").status_code == 404
    assert client.get("/forecast/0").status_code == 422


def test_forecast_intervals_and_private_customer_defaults(paths):
    data, root, runs = paths
    directory = runs["forecasting"]
    summary = directory / "summary.json"
    metadata = json.loads(summary.read_text(encoding="utf-8"))
    summary.write_text(
        json.dumps({**metadata, "interval_method": "validation residual quantiles"}),
        encoding="utf-8",
    )
    _write_rows(
        directory / "forecast_intervals.parquet",
        [
            {
                "product_id": 101,
                "target_week": 103,
                "horizon": 2,
                "p10": 3.0,
                "p50": 5.0,
                "p90": 8.0,
            }
        ],
    )
    with TestClient(create_app(ArtifactStore(data, root))) as api:
        assert api.get("/forecast/101").json()["intervals"][0]["p90"] == 8.0
        for endpoint in ("churn", "value"):
            result = api.get(f"/customers/{endpoint}?segment=Loyal").json()
            assert result["total"] == 2 and result["items"] == []
            assert result["household_rows_exposed"] is False


def test_pricing_candidate_refusal_and_invalid_input(client):
    result = client.get("/pricing/101").json()
    assert result["prices"][0]["shelf_price_index"] is None
    assert result["profile"]["scenario_eligible"] is True
    result = client.post("/pricing/optimize", json=PRICE_BODY).json()
    assert result["status"] == "scenario_candidate"
    assert result["candidate"]["price"] == 2.20
    assert result["grid"][0]["price"] == 1.80
    result = client.post(
        "/pricing/optimize", json={**PRICE_BODY, "objective": "revenue"}
    ).json()
    assert result["objective"] == "revenue"
    assert result["candidate"]["price"] == 1.80
    precise = client.post(
        "/pricing/optimize", json={**PRICE_BODY, "current_price": "2.00001"}
    )
    assert precise.status_code == 200 and precise.json()["grid"][0]["price"] == 1.81
    refusal = client.post(
        "/pricing/optimize", json={**PRICE_BODY, "product_id": 201}
    ).json()
    assert refusal["status"] == "no_candidate" and refusal["reasons"] == [
        "inadequate_support"
    ]
    unknown = client.post(
        "/pricing/optimize", json={**PRICE_BODY, "product_id": 999}
    ).json()
    assert unknown["reasons"] == ["product_not_modeled"]
    for changed in (
        {"minimum_price": "3"},
        {"minimum_margin": "1"},
        {"current_price": "NaN"},
        {"extra": True},
    ):
        assert (
            client.post("/pricing/optimize", json={**PRICE_BODY, **changed}).status_code
            == 422
        )


def test_latest_customer_scores_filter_before_pagination(client):
    assert client.get("/customers/segments").json()["cutoff_day"] == 711
    churn = client.get("/customers/churn?segment=Loyal&limit=1").json()
    assert churn["horizon_days"] == 60 and churn["total"] == 2
    assert churn["items"] == [
        {
            "household_key": 5,
            "rfm_segment": "Loyal",
            "inactivity_risk": 0.4,
            "predicted_inactive": True,
        }
    ]
    assert churn["mean_inactivity_risk"] == pytest.approx(0.3)
    value = client.get("/customers/value?segment=Loyal&limit=1&offset=1").json()
    assert value["horizon_days"] == 90
    assert value["total_predicted_revenue_usd"] == 256.5
    assert value["items"][0]["household_key"] == 8
    assert (
        client.get("/customers/churn?segment=unknown").json()["mean_inactivity_risk"]
        is None
    )


def test_missing_snapshot_and_missing_artifact_are_actionable(paths, tmp_path):
    with TestClient(create_app(ArtifactStore(tmp_path / "missing", paths[1]))) as api:
        assert api.get("/health/live").json() == {"status": "alive"}
        assert api.get("/health").status_code == 503
        assert "prepare" in api.get("/products").json()["detail"]["message"]
    paths[2]["forecasting"].joinpath("forecasts.parquet").unlink()
    with TestClient(create_app(ArtifactStore(*paths[:2]))) as api:
        assert api.get("/health").json()["artifacts"]["forecasting"]["ready"] is False
        failed = api.get("/forecast/101")
        assert (
            failed.status_code == 503
            and "offline" in failed.json()["detail"]["message"]
        )
        assert api.get("/products?limit=1").status_code == 200


def test_discovery_skips_incomplete_and_mismatched_runs_and_honors_pin(paths):
    data, root, runs = paths
    primary = runs["forecasting"]
    bad = primary.with_name("2" * 32)
    bad.mkdir()
    metadata = json.loads((primary / "summary.json").read_text(encoding="utf-8"))
    (bad / "summary.json").write_text(
        json.dumps({**metadata, "snapshot_id": "b" * 64}), encoding="utf-8"
    )
    os.utime(bad / "summary.json", ns=(1_900_000_000_000_000_000,) * 2)
    assert ArtifactStore(data, root).require_run("forecasting").run_id == RUN
    pinned = ArtifactStore(data, root, run_ids={"forecasting": bad.name})
    assert "forecasting" not in pinned.runs
    assert "forecasting" in pinned.run_errors
    (primary / "forecasts.parquet").write_text("corrupt", encoding="utf-8")
    assert "forecasting" not in ArtifactStore(data, root).runs
