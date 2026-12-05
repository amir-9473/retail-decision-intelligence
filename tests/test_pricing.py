from dataclasses import replace
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from retail_intelligence.pricing.descriptive import descriptive_tables
from retail_intelligence.pricing.elasticity import fit_price_slope, scenario_gate
from retail_intelligence.pricing.panel import unit_prices
from retail_intelligence.pricing.scenario import ScenarioRequest, simulate_price


def _synthetic_market() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    stores = np.repeat(np.arange(10), 20)
    weeks = np.tile(np.arange(1, 21), 10)
    log_price = 0.6 + 0.03 * stores + 0.005 * weeks + rng.normal(0, 0.12, len(stores))
    discount = rng.uniform(0, 0.10, len(stores))
    log_quantity = 5 - 1.8 * log_price + 0.08 * stores - 0.02 * weeks + 0.5 * discount
    log_quantity += rng.normal(0, 0.01, len(stores))
    return pd.DataFrame(
        {
            "store_id": stores,
            "week_no": weeks,
            "retailer_price": np.exp(log_price),
            "sales_quantity": np.exp(log_quantity),
            "discount_rate": discount,
            # This control deliberately duplicates a subset of the fixed store effects.
            "promotion_state": np.where(stores < 4, "display_only", "unknown"),
        }
    )


def _request() -> ScenarioRequest:
    return ScenarioRequest(
        101,
        Decimal("5"),
        Decimal("3"),
        Decimal("8"),
        Decimal("2"),
        Decimal("0.30"),
        Decimal("0.25"),
    )


def _profile() -> dict:
    return {
        "product_id": 101,
        "scenario_eligible": True,
        "reasons": [],
        "support_low": 3,
        "support_high": 8,
        "reference_price": 5,
        "reference_quantity": 100,
        "elasticity": -2,
        "ci_low": -2.4,
        "ci_high": -1.6,
    }


def test_prices_use_money_sums_and_positive_quantity_as_denominator() -> None:
    amounts = pd.DataFrame(
        {
            "sales_quantity": [4, 0],
            "sales_revenue_cents": [560, 0],
            "customer_paid_cents": [500, 0],
            "regular_shelf_cents": [640, 0],
        }
    )
    prices = unit_prices(amounts)
    assert prices.loc[
        0, ["retailer_price", "customer_price", "shelf_price"]
    ].tolist() == [1.4, 1.25, 1.6]
    assert prices.loc[0, "discount_rate"] == pytest.approx((640 - 500) / 640)
    assert (
        prices.loc[
            1, ["retailer_price", "customer_price", "shelf_price", "discount_rate"]
        ]
        .isna()
        .all()
    )


def test_fixed_effects_recover_synthetic_elasticity_with_redundant_nuisance_terms() -> (
    None
):
    fit = fit_price_slope(
        _synthetic_market(), controls=True, effects=("store_id", "week_no")
    )
    assert fit["status"] == "estimated"
    assert fit["coefficient"] == pytest.approx(-1.8, abs=0.03)
    assert fit["ci_high"] < 0
    assert fit["design_rank"] == fit["design_columns"]
    assert fit["aliased_nuisance_columns"] == 1


def test_price_with_only_common_weekly_changes_is_unidentified_with_week_effects() -> (
    None
):
    frame = _synthetic_market()
    frame["retailer_price"] = 1 + frame["week_no"] / 10
    fit = fit_price_slope(frame, controls=True, effects=("store_id", "week_no"))
    assert fit["status"] == "price_not_identified_with_controls"


def test_gate_requires_corrected_significance_and_temporal_stability() -> None:
    primary = {
        "status": "estimated",
        "coefficient": -1.5,
        "ci_high": -0.5,
        "price_vif": 2.0,
        "design_rank": 5,
        "design_columns": 5,
    }
    reference = {
        "reference_price": 4,
        "support_low": 3,
        "support_high": 5,
        "reference_min_stores_per_week": 9,
        "reference_required_stores_per_week": 8,
    }
    early = {"status": "estimated", "coefficient": -1.3}
    late = {"status": "estimated", "coefficient": -1.0}
    assert scenario_gate(primary, early, late, reference, 0.03) == []
    late["coefficient"] = 0.2
    assert scenario_gate(primary, early, late, reference, 0.2) == [
        "adjusted_p_value_above_threshold",
        "unstable_elasticity_across_periods",
    ]


def test_observed_price_response_does_not_bridge_unobserved_weeks() -> None:
    panel = pd.DataFrame(
        {
            "product_id": [1, 1, 1],
            "store_id": [1, 1, 1],
            "week_no": [1, 2, 4],
            "sales_quantity": [5, 6, 12],
            "sales_revenue_cents": [1000, 1080, 1200],
            "customer_paid_cents": [1000, 1080, 1200],
            "regular_shelf_cents": [1000, 1200, 2400],
            "shelf_price_index": [100, 100, 100],
            "promotion_state": ["unknown", "display_only", "unknown"],
        }
    )
    result = descriptive_tables(unit_prices(panel))["price_response"]
    assert len(result) == 1
    assert result.iloc[0]["price_direction"] == "cut"
    assert result.iloc[0]["adjacent_observations"] == 1
    assert result.iloc[0]["median_quantity_change"] == pytest.approx(0.20)


def test_scenario_respects_every_constraint_and_finds_known_synthetic_optimum() -> None:
    result = simulate_price(_request(), _profile())
    assert result["status"] == "scenario_candidate"
    assert result["feasible_price_bounds"] == [3.5, 6.5]
    assert len(result["grid"]) == 301
    assert result["candidate"]["price"] == 4
    assert result["candidate"]["expected_quantity"] == pytest.approx(156.25)
    assert result["candidate"]["expected_revenue"] == pytest.approx(625)
    assert result["candidate"]["expected_gross_profit"] == pytest.approx(312.5)
    assert result["candidate"]["gross_margin"] == pytest.approx(0.5)
    assert all(
        3.5 <= row["price"] <= 6.5 and row["gross_margin"] >= 0.25
        for row in result["grid"]
    )


def test_scenario_uses_cent_grid_inside_observed_and_margin_bounds() -> None:
    profile = {**_profile(), "support_low": 3.005, "support_high": 6.004}
    request = replace(
        _request(),
        minimum_price=Decimal("3.001"),
        maximum_change=Decimal("1"),
        unit_cost=Decimal("3"),
        minimum_margin=Decimal("0.20"),
    )
    result = simulate_price(request, profile)
    assert result["grid"][0]["price"] == 3.75
    assert result["grid"][-1]["price"] == 6
    assert (
        result["candidate"]["quantity_sensitivity_low"]
        <= result["candidate"]["expected_quantity"]
        <= result["candidate"]["quantity_sensitivity_high"]
    )


@pytest.mark.parametrize(
    "request_override,profile,reason",
    [
        ({}, None, "product_not_modeled"),
        (
            {},
            {**_profile(), "scenario_eligible": False, "reasons": ["collinear_design"]},
            "collinear_design",
        ),
        (
            {"current_price": Decimal("9")},
            _profile(),
            "current_price_outside_central_support",
        ),
        (
            {"unit_cost": Decimal("7")},
            _profile(),
            "no_cent_price_meets_all_constraints",
        ),
    ],
)
def test_scenario_declines_unsupported_or_infeasible_cases(
    request_override: dict, profile: dict | None, reason: str
) -> None:
    result = simulate_price(replace(_request(), **request_override), profile)
    assert result["status"] == "no_candidate"
    assert result["candidate"] is None
    assert result["grid"] == []
    assert result["reasons"] == [reason]


def test_scenario_rejects_nonfinite_values_and_invalid_percentage_bounds() -> None:
    with pytest.raises(ValueError, match="finite"):
        replace(_request(), unit_cost=Decimal("NaN"))
    with pytest.raises(ValueError, match="below 100%"):
        replace(_request(), minimum_margin=Decimal("1"))


def test_scenario_keeps_the_exact_optimum_on_a_sparse_display_grid() -> None:
    request = replace(
        _request(),
        minimum_price=Decimal("3"),
        maximum_price=Decimal("150"),
        current_price=Decimal("80"),
        unit_cost=Decimal("37.13"),
        maximum_change=Decimal("1"),
    )
    profile = {**_profile(), "support_high": 150.0}
    profit = simulate_price(request, profile)
    revenue = simulate_price(replace(request, objective="revenue"), profile)
    assert profit["grid_step_cents"] > 1
    assert profit["candidate"]["price"] == 74.26
    assert revenue["candidate"]["price"] == 49.51
    assert (
        revenue["candidate"]["revenue_sensitivity_low"]
        <= revenue["candidate"]["expected_revenue"]
        <= revenue["candidate"]["revenue_sensitivity_high"]
    )
