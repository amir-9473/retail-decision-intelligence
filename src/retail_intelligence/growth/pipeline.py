"""Publish a complete growth analysis for one validated snapshot."""

import json
from pathlib import Path
from uuid import uuid4

import pandas as pd

from retail_intelligence.analytics.metrics import eligible_purchases, read_transactions
from retail_intelligence.data.prepare import read_manifest
from retail_intelligence.growth.basket import basket_rules
from retail_intelligence.growth.campaigns import (
    BOOTSTRAP_DRAWS,
    SEED,
    WINDOW_DAYS,
    campaign_tables,
)
from retail_intelligence.growth.cohorts import PERIOD_DAYS, cohort_tables
from retail_intelligence.growth.figures import render_retention_heatmap


def run_growth_analysis(
    snapshot: Path,
    output_root: Path,
    *,
    max_products: int = 100,
    min_support: float = 0.002,
    min_confidence: float = 0.10,
    min_lift: float = 1.20,
) -> Path:
    if not (
        1 <= max_products <= 500
        and 0 < min_support <= 1
        and 0 < min_confidence <= 1
        and 1 <= min_lift < float("inf")
    ):
        raise ValueError("Invalid product cap, support, confidence or lift")
    manifest = read_manifest(snapshot)
    lines = read_transactions(snapshot)
    days = lines["day"]
    if days.empty:
        raise ValueError("Growth analytics requires observed transaction days")
    first, last = int(days.min()), int(days.max())
    if days.nunique() != last - first + 1:
        raise ValueError("Growth analytics requires contiguous observation days")
    purchases, items, audit = eligible_purchases(lines)
    if purchases.empty:
        raise ValueError("Growth analytics requires eligible receipts")
    audit["transaction_lines"] = len(lines)
    audit["source_revenue_cents"] = int(lines["sales_revenue_cents"].sum())
    audit["eligible_revenue_cents"] = int(purchases["sales_revenue_cents"].sum())
    del lines

    retention, activity, repeat = cohort_tables(purchases, first, last)
    catalog = pd.read_parquet(snapshot / "product.parquet")
    products, rules = basket_rules(
        items,
        catalog,
        len(purchases),
        max_products=max_products,
        min_support=min_support,
        min_confidence=min_confidence,
        min_lift=min_lift,
    )
    campaign_stems = ("campaign_desc", "campaign_table", "coupon", "coupon_redempt")
    descriptions, assignments, coupons, redemptions = (
        pd.read_parquet(snapshot / f"{stem}.parquet") for stem in campaign_stems
    )
    campaign_frames, campaign_audit = campaign_tables(
        purchases,
        descriptions,
        assignments,
        coupons,
        redemptions,
        first,
        last,
    )
    frames = {
        "cohort_retention": retention,
        "period_activity": activity,
        "cohort_repeat_28d": repeat,
        "basket_products": products,
        "basket_rules": rules,
        **campaign_frames,
    }
    summary = {
        "snapshot_id": manifest["snapshot_id"],
        "first_day": first,
        "last_day": last,
        "purchase_scope": audit,
        "cohorts": {
            "period_days": PERIOD_DAYS,
            "cohorts": len(repeat),
            "full_followup_households": int(repeat["eligible_households"].sum()),
            "repeat_within_28d_households": int(repeat["repeat_households"].sum()),
        },
        "basket": {
            "max_products": max_products,
            "min_support": min_support,
            "min_confidence": min_confidence,
            "min_lift": min_lift,
            "selected_products": len(products),
            "rules": len(rules),
        },
        "campaigns": {
            **campaign_audit,
            "comparison_window_days": WINDOW_DAYS,
            "bootstrap_draws": BOOTSTRAP_DRAWS,
            "seed": SEED,
            "full_coverage_campaigns": int(
                campaign_frames["campaign_summary"]["paired_comparison_complete"].sum()
            )
            if len(descriptions)
            else 0,
        },
    }
    output = output_root / manifest["snapshot_id"] / uuid4().hex
    stage = output.with_name(f".{output.name}.writing")
    stage.mkdir(parents=True)
    try:
        for name, table in frames.items():
            table.to_parquet(stage / f"{name}.parquet", index=False)
        render_retention_heatmap(retention, stage / "cohort_retention.png")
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
