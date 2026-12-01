"""Fit and persist the reproducible pricing analysis from a validated snapshot."""

import json
from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from retail_intelligence.data.prepare import read_manifest
from retail_intelligence.pricing.descriptive import (
    PRICE_CHANGE_THRESHOLD,
    descriptive_tables,
)
from retail_intelligence.pricing.elasticity import (
    MAX_PRICE_VIF,
    PRIMARY_MODEL,
    SCENARIO_Q_LIMIT,
    estimate_elasticities,
)
from retail_intelligence.pricing.figures import render_pricing
from retail_intelligence.pricing.panel import (
    PricingConfig,
    build_pricing_panel,
)


def run_pricing(snapshot: Path, output_root: Path, config: PricingConfig) -> Path:
    manifest = read_manifest(snapshot)
    panel, diagnostics, weeks = build_pricing_panel(snapshot, config)
    estimates, profiles = estimate_elasticities(panel, weeks, config)
    descriptions = descriptive_tables(panel)
    frames = {
        "store_week_panel": panel,
        "screening": diagnostics,
        "elasticity_estimates": estimates,
        "elasticity_profiles": profiles,
        **descriptions,
    }
    primary = estimates.loc[
        estimates["model"].eq(PRIMARY_MODEL) & estimates["segment"].eq("all")
    ]
    pooled = estimates.loc[estimates["product_id"].isna()]
    summary = {
        "snapshot_id": manifest["snapshot_id"],
        "configuration": asdict(config),
        "versions": {
            name: version(name)
            for name in ("pandas", "statsmodels", "numpy", "pyarrow")
        },
        "panel_grain": "product-store-source-week with positive observed sales quantity and positive retailer unit receipts",
        "price_basis": "retailer receipts per observed unit",
        "first_week": min(weeks),
        "last_week": max(weeks),
        "complete_weeks": len(weeks),
        "product_store_weeks": len(panel),
        "promotion_store_weeks": panel["promotion_state"].value_counts().to_dict(),
        "screened_products": len(diagnostics),
        "products_meeting_support": int(diagnostics["meets_data_support"].sum()),
        "products_modeled": len(profiles),
        "scenario_eligible_products": [
            int(value)
            for value in profiles.loc[profiles["scenario_eligible"], "product_id"]
        ],
        "scenario_exclusion_counts": dict(
            Counter(reason for reasons in profiles["reasons"] for reason in reasons)
        ),
        "scenario_gates": {
            "maximum_bh_adjusted_p_value": SCENARIO_Q_LIMIT,
            "maximum_price_vif": MAX_PRICE_VIF,
            "support_quantiles": [0.05, 0.95],
        },
        "descriptive_price_change_threshold": PRICE_CHANGE_THRESHOLD,
        "primary_estimates": json.loads(
            primary.to_json(orient="records", double_precision=15)
        ),
        "pooled_estimate": json.loads(
            pooled.to_json(orient="records", double_precision=15)
        )[0],
    }
    output = output_root / manifest["snapshot_id"] / uuid4().hex
    stage = output.with_name(f".{output.name}.writing")
    stage.mkdir(parents=True)
    try:
        for name, frame in frames.items():
            frame.to_parquet(stage / f"{name}.parquet", index=False)
        example = int(diagnostics.loc[diagnostics["selected"], "product_id"].iloc[0])
        render_pricing(
            descriptions["weekly_prices"],
            estimates,
            example,
            stage / "pricing_patterns.png",
        )
        (stage / "summary.json").write_text(
            json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        stage.rename(output)
    finally:
        if stage.exists():
            for file in stage.iterdir():
                file.unlink()
            stage.rmdir()
    return output
