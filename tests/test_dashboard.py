"""Verify dashboard behavior with synthetic API responses."""

from decimal import Decimal
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from retail_intelligence.dashboard import client, commercial
from retail_intelligence.pricing.scenario import ScenarioRequest, simulate_price

APP = Path(__file__).parents[1] / "src/retail_intelligence/dashboard/app.py"


def test_sidebar_navigation_stays_stable_across_query_changes(monkeypatch):
    for view in (commercial.forecast, commercial.pricing, commercial.simulator):
        monkeypatch.setattr(commercial, view.__name__, lambda: None)

    app = AppTest.from_file(str(APP))
    app.query_params["view"] = "demand"
    app.run()
    radio_id = app.radio[0].id
    for title, slug in (
        ("Pricing Intelligence", "pricing"),
        ("Price Simulator", "simulator"),
    ):
        app.radio[0].set_value(title).run()
        assert title in [heading.value for heading in app.title]
        assert app.query_params["view"] == slug
        app.run()
        assert app.radio[0].id == radio_id
        assert app.radio[0].value == title


@pytest.mark.parametrize(
    ("segments_available", "message"),
    [
        (False, "The prepared segments are unavailable."),
        (True, "The selected run has no household segments."),
    ],
)
def test_executive_overview_keeps_working_without_segments(
    monkeypatch, segments_available, message
):
    seen = []

    def get(path: str, **params):
        if path == "/analytics/overview":
            return {
                "overall": {
                    "sales_revenue_cents": 123400,
                    "average_order_value_cents": 3400,
                    "active_households": 12,
                    "baskets": 14,
                },
                "top_categories": [],
            }
        if path == "/analytics/sales":
            seen.append(params["grain"])
            return {
                "items": [
                    {"period": 1, "sales_revenue_cents": 123400, "complete": False}
                ]
            }
        if segments_available:
            return {"rfm": []}
        raise client.APIError("The prepared segments are unavailable.")

    monkeypatch.setattr(client, "get", get)
    app = AppTest.from_file(str(APP)).run()
    assert not app.exception
    assert app.metric[0].value == "$1,234.00"
    assert app.info[0].value == message
    app.selectbox[0].set_value("28-day period").run()
    assert seen == ["week", "period_28d"]


def test_price_simulator_submits_a_hypothetical_cost_and_displays_refusal(monkeypatch):
    def get(path: str, **params):
        if path == "/products":
            return {
                "items": [
                    {
                        "product_id": 101,
                        "sub_commodity_desc": "SNACKS",
                        "commodity_desc": None,
                        "department": None,
                    }
                ]
            }
        return {"prices": [{"retailer_price": 2.00}]}

    recorded = []

    def post(path: str, payload: dict):
        recorded.append((path, payload))
        if payload["unit_cost"] == "0.79":
            request = ScenarioRequest(
                **{
                    name: Decimal(value)
                    if name not in ("product_id", "objective")
                    else value
                    for name, value in payload.items()
                }
            )
            return simulate_price(
                request,
                {
                    "product_id": 101,
                    "scenario_eligible": True,
                    "support_low": 1.8,
                    "support_high": 2.2,
                    "reference_price": 2,
                    "reference_quantity": 20,
                    "elasticity": -1.2,
                    "ci_low": -1.5,
                    "ci_high": -0.9,
                },
            )
        return {"status": "no_candidate", "reasons": ["inadequate_support"]}

    monkeypatch.setattr(client, "get", get)
    monkeypatch.setattr(client, "post", post)
    app = AppTest.from_file(str(APP))
    app.query_params["view"] = "simulator"
    app.run()
    assert not app.exception
    app.button[0].click().run()
    assert "hypothetical unit cost" in app.warning[0].value
    assert not recorded
    app.number_input[3].set_value(0.80)
    app.button[0].click().run()
    assert not app.exception
    assert recorded[0][0] == "/pricing/optimize"
    assert recorded[0][1]["unit_cost"] == "0.8"
    assert recorded[0][1]["maximum_change"] == "0.15"
    assert app.info[0].value == "This scenario has no supported price recommendation."
    assert any("Inadequate support" in node.value for node in app.markdown)
    app.number_input[3].set_value(0.79)
    app.button[0].click().run()
    assert not app.exception
    assert app.metric[0].value == "$2.20"
    assert app.metric[3].label == "Estimated gross profit"


def test_dashboard_surfaces_api_failure(monkeypatch):
    def get(path: str, **params):
        raise client.APIError("Check that the local API service is running.")

    monkeypatch.setattr(client, "get", get)
    app = AppTest.from_file(str(APP)).run()
    assert not app.exception
    assert "local API service" in app.error[0].value
