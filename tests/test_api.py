"""Exercise the API with synthetic Parquet fixtures and real route handlers."""

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from retail_intelligence import __version__
from retail_intelligence.api.app import create_app
from retail_intelligence.api.artifacts import ArtifactStore
from tests.synthetic_artifacts import RUN, write_fixture, write_rows

PRICE_BODY = {
    "product_id": 101,
    "current_price": "2.00",
    "minimum_price": "1.80",
    "maximum_price": "2.30",
    "unit_cost": "0.80",
    "maximum_change": "0.10",
    "minimum_margin": "0.20",
}


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path, dict]:
    return write_fixture(tmp_path)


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
    openapi = client.get("/openapi.json").json()
    assert openapi["info"]["version"] == __version__
    methods = openapi["paths"]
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


def test_synthetic_growth_views_can_filter_empty_tables(client):
    for path in ("/growth/basket-rules", "/growth/basket-rules?product_id=101"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()["items"] == []
    assert client.get("/growth/campaigns?campaign=101").status_code == 404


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
    write_rows(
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
