"""Estimate descriptive own-price slopes and assess their scenario eligibility."""

import math
from functools import partial

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests

from retail_intelligence.pricing.panel import PRICE_COL, PricingConfig

PRIMARY_MODEL = "store_week_fixed_effects"
SCENARIO_Q_LIMIT = 0.10
MAX_PRICE_VIF = 10.0


def fit_price_slope(
    frame: pd.DataFrame,
    *,
    levels: bool = False,
    controls: bool = False,
    effects: tuple[str, ...] = (),
    min_stores: int = 8,
) -> dict:
    """Use explicit fixed effects and store-clustered inference for an interpretable slope."""
    stores = frame["store_id"].nunique()
    result = {
        "observations": len(frame),
        "stores": int(stores),
        "status": "insufficient_support",
        "coefficient": None,
        "ci_low": None,
        "ci_high": None,
        "p_value": None,
    }
    if stores < min_stores or frame[PRICE_COL].nunique() < 2:
        return result
    if frame["sales_quantity"].nunique() < 2:
        return {**result, "status": "quantity_has_no_variation"}
    price = frame[PRICE_COL] if levels else np.log(frame[PRICE_COL])
    quantity = frame["sales_quantity"] if levels else np.log(frame["sales_quantity"])
    design = pd.DataFrame({"constant": 1.0, "price": price}, index=frame.index)
    if controls:
        if frame["discount_rate"].nunique() > 1:
            design["discount_rate"] = frame["discount_rate"]
        design = design.join(
            pd.get_dummies(
                frame["promotion_state"],
                prefix="promotion",
                drop_first=True,
                dtype=float,
            )
        )
    if effects:
        design = design.join(
            pd.get_dummies(
                frame[list(effects)].astype("str"), drop_first=True, dtype=float
            )
        )
    if len(frame) <= len(design.columns) + min_stores:
        return result

    others = design.drop(columns="price").to_numpy()
    u, singular, _ = np.linalg.svd(others, full_matrices=False)
    tolerance = singular[0] * max(others.shape) * np.finfo(float).eps
    nuisance_rank = int(np.count_nonzero(singular > tolerance))
    basis = u[:, :nuisance_rank]
    conditional = price.to_numpy() - basis @ (basis.T @ price.to_numpy())
    partial_variation = float(np.dot(conditional, conditional))
    total_variation = float(((price - price.mean()) ** 2).sum())
    if partial_variation <= 1e-10 * total_variation:
        return {**result, "status": "price_not_identified_with_controls"}
    vif = max(1.0, total_variation / partial_variation)
    aliased_controls = others.shape[1] - nuisance_rank
    if aliased_controls:
        # Preserve the span of the nuisance effects without counting redundant columns.
        design = pd.DataFrame(
            basis,
            columns=[f"control_{i}" for i in range(nuisance_rank)],
            index=frame.index,
        ).assign(price=price)
    fitted = sm.OLS(quantity.astype(float), design, missing="raise", hasconst=True).fit(
        cov_type="cluster",
        cov_kwds={
            "groups": frame["store_id"].to_numpy(),
            "use_correction": True,
            "df_correction": True,
        },
        use_t=True,
    )
    beta, p = float(fitted.params["price"]), float(fitted.pvalues["price"])
    low, high = map(float, fitted.conf_int().loc["price"])
    if not all(math.isfinite(value) for value in (beta, p, low, high)):
        return {**result, "status": "undefined_cluster_inference", "price_vif": vif}
    return {
        **result,
        "status": "estimated",
        "coefficient": beta,
        "ci_low": low,
        "ci_high": high,
        "p_value": p,
        "r_squared": float(fitted.rsquared),
        "price_vif": vif,
        "residual_price_sd": float(np.sqrt(partial_variation / len(frame))),
        "design_columns": len(design.columns),
        "design_rank": int(fitted.model.rank),
        "aliased_nuisance_columns": aliased_controls,
    }


def _reference(frame: pd.DataFrame, recent_weeks: list[int]) -> dict:
    recent = frame.loc[frame["week_no"].isin(recent_weeks)]
    stores_by_week = (
        recent.groupby("week_no")["store_id"]
        .nunique()
        .reindex(recent_weeks, fill_value=0)
    )
    required_stores = math.ceil(frame["store_id"].nunique() / 2)
    support_low, support_high = frame[PRICE_COL].quantile([0.05, 0.95])
    price = (
        float(
            recent["sales_revenue_cents"].sum() / recent["sales_quantity"].sum() / 100
        )
        if not recent.empty
        else None
    )
    quantity = (
        float(recent["sales_quantity"].sum() / len(recent_weeks))
        if not recent.empty
        else None
    )
    return {
        "support_low": float(support_low),
        "support_high": float(support_high),
        "observed_min_price": float(frame[PRICE_COL].min()),
        "observed_max_price": float(frame[PRICE_COL].max()),
        "reference_price": price,
        "reference_quantity": quantity,
        "reference_start_week": recent_weeks[0],
        "reference_end_week": recent_weeks[-1],
        "reference_min_stores_per_week": int(stores_by_week.min()),
        "reference_required_stores_per_week": required_stores,
    }


def scenario_gate(
    primary: dict, early: dict, late: dict, reference: dict, q_value: float | None
) -> list[str]:
    """Return all reasons an observational curve should not produce a price candidate."""
    if primary["status"] != "estimated":
        return [primary["status"]]
    reasons = []
    if primary["coefficient"] >= 0 or primary["ci_high"] >= 0:
        reasons.append("negative_elasticity_not_supported_by_ci")
    if q_value is None or q_value > SCENARIO_Q_LIMIT:
        reasons.append("adjusted_p_value_above_threshold")
    if (
        primary["price_vif"] > MAX_PRICE_VIF
        or primary["design_rank"] < primary["design_columns"]
    ):
        reasons.append("collinear_design")
    if early["status"] != "estimated" or late["status"] != "estimated":
        reasons.append("insufficient_temporal_stability_evidence")
    elif max(early["coefficient"], late["coefficient"]) >= 0 or abs(
        early["coefficient"] - late["coefficient"]
    ) > max(1.0, abs(primary["coefficient"])):
        reasons.append("unstable_elasticity_across_periods")
    if (
        reference["reference_min_stores_per_week"]
        < reference["reference_required_stores_per_week"]
    ):
        reasons.append("insufficient_recent_store_coverage")
    anchor = reference["reference_price"]
    if (
        anchor is None
        or not reference["support_low"] <= anchor <= reference["support_high"]
    ):
        reasons.append("reference_price_outside_central_support")
    return reasons


def estimate_elasticities(
    panel: pd.DataFrame, weeks: list[int], config: PricingConfig
) -> tuple[pd.DataFrame, pd.DataFrame]:
    cut = weeks[(len(weeks) - 1) // 2]
    effects = ("store_id", "week_no")
    estimates = []
    profiles = []
    primary_models = []
    fit = partial(fit_price_slope, min_stores=config.min_stores)
    for product_id, frame in panel.groupby("product_id", sort=True):
        specifications = [
            ("levels_ols", "all", fit(frame, levels=True)),
            ("log_log", "all", fit(frame)),
            ("log_log_adjusted", "all", fit(frame, controls=True)),
        ]
        primary = fit(frame, controls=True, effects=effects)
        early = fit(frame.loc[frame["week_no"].le(cut)], controls=True, effects=effects)
        late = fit(frame.loc[frame["week_no"].gt(cut)], controls=True, effects=effects)
        specifications.extend(
            [
                (PRIMARY_MODEL, "all", primary),
                (PRIMARY_MODEL, "early", early),
                (PRIMARY_MODEL, "late", late),
            ]
        )
        estimates.extend(
            {
                "product_id": int(product_id),
                "model": model,
                "segment": segment,
                **result,
            }
            for model, segment, result in specifications
        )
        primary_models.append((int(product_id), frame, primary, early, late))

    valid_p = {
        product_id: main["p_value"]
        for product_id, _, main, _, _ in primary_models
        if main["status"] == "estimated"
    }
    adjusted = (
        multipletests(list(valid_p.values()), method="fdr_bh")[1] if valid_p else []
    )
    q_values = {
        product_id: float(value)
        for product_id, value in zip(valid_p, adjusted, strict=True)
    }
    for product_id, frame, main, early, late in primary_models:
        reference = _reference(frame, weeks[-4:])
        q_value = q_values.get(product_id)
        reasons = scenario_gate(main, early, late, reference, q_value)
        profiles.append(
            {
                "product_id": product_id,
                "scenario_eligible": not reasons,
                "reasons": reasons,
                "elasticity": main.get("coefficient"),
                "ci_low": main.get("ci_low"),
                "ci_high": main.get("ci_high"),
                "q_value": q_value,
                "price_vif": main.get("price_vif"),
                "early_elasticity": early.get("coefficient"),
                "late_elasticity": late.get("coefficient"),
                "stability_cut_week": cut,
                **reference,
            }
        )

    pooled = fit_price_slope(
        panel,
        controls=True,
        effects=("product_id", *effects),
        min_stores=config.min_stores,
    )
    estimates.append(
        {
            "product_id": None,
            "model": "pooled_product_store_week_fixed_effects",
            "segment": "all",
            **pooled,
        }
    )
    results = pd.DataFrame(estimates)
    results["product_id"] = results["product_id"].astype("Int64")
    results["q_value"] = (
        results["product_id"]
        .map(q_values)
        .where(results["model"].eq(PRIMARY_MODEL) & results["segment"].eq("all"))
    )
    return results, pd.DataFrame(profiles)
