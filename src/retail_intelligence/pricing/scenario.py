"""Constrain a price grid and project one week under stated price and cost assumptions."""

import math
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Literal

CENT = Decimal("0.01")
Objective = Literal["gross_profit", "revenue"]


@dataclass(frozen=True)
class ScenarioRequest:
    product_id: int
    current_price: Decimal
    minimum_price: Decimal
    maximum_price: Decimal
    unit_cost: Decimal
    maximum_change: Decimal
    minimum_margin: Decimal
    objective: Objective = "gross_profit"

    def __post_init__(self) -> None:
        if self.objective not in ("gross_profit", "revenue"):
            raise ValueError("Choose gross_profit or revenue")
        money = (
            self.current_price,
            self.minimum_price,
            self.maximum_price,
            self.unit_cost,
        )
        if self.product_id <= 0 or not all(
            value.is_finite() and math.isfinite(float(value))
            for value in (*money, self.maximum_change, self.minimum_margin)
        ):
            raise ValueError(
                "A positive product ID and finite prices, cost and percentages are required"
            )
        if (
            min(money[:3]) <= 0
            or self.minimum_price > self.maximum_price
            or self.unit_cost < 0
        ):
            raise ValueError(
                "Use positive ordered prices and a nonnegative hypothetical unit cost"
            )
        if not 0 <= self.maximum_change <= 1 or not 0 <= self.minimum_margin < 1:
            raise ValueError(
                "Use a maximum change from 0% to 100% and a minimum margin below 100%"
            )


def _economics(price: Decimal, unit_cost: Decimal, numeric: dict[str, float]) -> dict:
    ratio = float(price) / numeric["reference_price"]
    quantity = numeric["reference_quantity"] * ratio ** numeric["elasticity"]
    quantities = sorted(
        numeric["reference_quantity"] * ratio ** numeric[key]
        for key in ("ci_low", "ci_high")
    )
    profit_per_unit = float(price - unit_cost)
    result = {
        "price": float(price),
        "expected_quantity": quantity,
        "expected_revenue": float(price) * quantity,
        "expected_gross_profit": profit_per_unit * quantity,
        "gross_margin": float((price - unit_cost) / price),
        "quantity_sensitivity_low": quantities[0],
        "quantity_sensitivity_high": quantities[1],
        "revenue_sensitivity_low": float(price) * quantities[0],
        "revenue_sensitivity_high": float(price) * quantities[1],
        "gross_profit_sensitivity_low": min(profit_per_unit * q for q in quantities),
        "gross_profit_sensitivity_high": max(profit_per_unit * q for q in quantities),
    }
    if not all(math.isfinite(value) for value in result.values()):
        raise OverflowError("Nonfinite scenario projection")
    return result


def simulate_price(request: ScenarioRequest, profile: dict | None) -> dict:
    """Return a conditional scenario or explain why no candidate is supported."""
    result = {
        "product_id": request.product_id,
        "kind": "observational_price_scenario",
        "price_basis": "retailer_receipts_per_unit",
        "quantity_period": "source_week_in_observed_core_stores",
        "hypothetical_unit_cost": float(request.unit_cost),
        "objective": request.objective,
        "candidate": None,
        "grid": [],
    }
    if profile is None or profile.get("product_id") != request.product_id:
        return {**result, "status": "no_candidate", "reasons": ["product_not_modeled"]}
    if not profile["scenario_eligible"]:
        return {**result, "status": "no_candidate", "reasons": list(profile["reasons"])}

    keys = (
        "support_low",
        "support_high",
        "reference_price",
        "reference_quantity",
        "elasticity",
        "ci_low",
        "ci_high",
    )
    try:
        numeric = {key: float(profile[key]) for key in keys}
    except (TypeError, ValueError, KeyError):
        return {**result, "status": "no_candidate", "reasons": ["invalid_profile"]}
    support_low, support_high = (
        Decimal(str(numeric[key])) for key in ("support_low", "support_high")
    )
    if (
        not all(math.isfinite(value) for value in numeric.values())
        or not 0
        < numeric["support_low"]
        <= numeric["reference_price"]
        <= numeric["support_high"]
        or numeric["reference_quantity"] <= 0
        or not numeric["ci_low"] <= numeric["elasticity"] <= numeric["ci_high"] < 0
    ):
        return {**result, "status": "no_candidate", "reasons": ["invalid_profile"]}
    result["central_observed_price_support"] = [float(support_low), float(support_high)]
    if not support_low <= request.current_price <= support_high:
        return {
            **result,
            "status": "no_candidate",
            "reasons": ["current_price_outside_central_support"],
        }

    lower = max(
        support_low,
        request.minimum_price,
        request.current_price * (1 - request.maximum_change),
        request.unit_cost / (1 - request.minimum_margin),
    )
    upper = min(
        support_high,
        request.maximum_price,
        request.current_price * (1 + request.maximum_change),
    )
    start = int((lower / CENT).to_integral_value(rounding=ROUND_CEILING))
    end = int((upper / CENT).to_integral_value(rounding=ROUND_FLOOR))
    result["reference"] = {
        key: numeric[key]
        for key in (
            "reference_price",
            "reference_quantity",
            "elasticity",
            "ci_low",
            "ci_high",
        )
    }
    result["feasible_price_bounds"] = (
        [float(lower), float(upper)] if lower <= upper else None
    )
    try:
        result["current"] = _economics(
            request.current_price, request.unit_cost, numeric
        )
    except OverflowError:
        return {**result, "status": "no_candidate", "reasons": ["nonfinite_projection"]}
    if start > end:
        return {
            **result,
            "status": "no_candidate",
            "reasons": ["no_cent_price_meets_all_constraints"],
        }

    step = max(1, (end - start + 1999) // 2000)
    cents = set(range(start, end + 1, step)) | {end}
    current_cents = request.current_price / CENT
    critical = [current_cents]
    elasticity = Decimal(str(numeric["elasticity"]))
    if request.objective == "gross_profit" and elasticity < -1:
        critical.append(elasticity * request.unit_cost / ((elasticity + 1) * CENT))
    for point in critical:
        for rounding in (ROUND_FLOOR, ROUND_CEILING):
            cent = int(point.to_integral_value(rounding=rounding))
            if start <= cent <= end:
                cents.add(cent)
    try:
        grid = [
            _economics(cent * CENT, request.unit_cost, numeric)
            for cent in sorted(cents)
        ]
    except OverflowError:
        return {**result, "status": "no_candidate", "reasons": ["nonfinite_projection"]}
    metric = f"expected_{request.objective}"
    flat = elasticity == -1 and (
        request.objective == "revenue" or request.unit_cost == 0
    )
    best = max(
        grid,
        key=lambda row: (
            0.0 if flat else row[metric],
            -abs(row["price"] - float(request.current_price)),
            -row["price"],
        ),
    )
    return {
        **result,
        "status": "scenario_candidate",
        "reasons": [],
        "grid_step_cents": step,
        "candidate": best,
        "grid": grid,
    }
