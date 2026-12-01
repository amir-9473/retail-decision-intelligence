"""Build retail KPI and EDA artifacts from a validated Parquet snapshot."""

import argparse
import json
import os
from pathlib import Path

import pyarrow.parquet as pq

from retail_intelligence.analytics.explore import (
    basket_distribution,
    pareto_abc,
    sales_breakdowns,
    sales_patterns,
    weekly_prices,
)
from retail_intelligence.analytics.metrics import (
    basket_totals,
    read_transactions,
    retail_kpis,
)
from retail_intelligence.analytics.postgres import compare_postgres
from retail_intelligence.data.prepare import read_manifest


def analyze_snapshot(
    snapshot: Path, output_root: Path, database_url: str | None, query_dir: Path
) -> Path:
    """Run retail analysis and publish aggregated tables and a figure locally."""
    from retail_intelligence.analytics.figures import render_overview

    manifest = read_manifest(snapshot)
    lines = read_transactions(snapshot)
    baskets = basket_totals(lines)
    kpis = retail_kpis(baskets)
    catalog = pq.read_table(
        snapshot / "product.parquet",
        columns=["product_id", "department", "commodity_desc", "sub_commodity_desc"],
    ).to_pandas()
    breakdowns = sales_breakdowns(lines, baskets, catalog)
    distribution, basket_quantiles = basket_distribution(baskets)
    weekday, anomalies, seasonality = sales_patterns(baskets, kpis)
    frames = {
        "kpis": kpis,
        **breakdowns,
        "product_abc": pareto_abc(breakdowns["products"]),
        "basket_distribution": distribution,
        "relative_weekday": weekday,
        "weekly_anomalies": anomalies,
        "weekly_prices": weekly_prices(lines, breakdowns["products"], kpis),
    }
    comparison = None
    mode = "parquet"
    if database_url:
        comparison, frames["promotions"] = compare_postgres(
            database_url, manifest["snapshot_id"], query_dir, kpis, breakdowns
        )
        mode = "postgres"

    overall = json.loads(
        kpis.loc[kpis["grain"].eq("all")].to_json(orient="records", double_precision=15)
    )[0]
    summary = {
        "snapshot_id": manifest["snapshot_id"],
        "overall": overall,
        "basket_value_quantiles_usd": basket_quantiles,
        "products_in_catalog": len(catalog),
        "products_with_observed_sales_lines": len(breakdowns["products"]),
        "week_52_pattern": seasonality,
        "postgres_reconciliation": comparison,
    }
    output = output_root / manifest["snapshot_id"] / mode
    output.mkdir(parents=True, exist_ok=True)
    for name, frame in frames.items():
        frame.to_parquet(output / f"{name}.parquet", index=False)
    render_overview(frames, output / "retail_patterns.png")
    (output / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/retail"))
    parser.add_argument(
        "--compare-postgres",
        action="store_true",
        help="Compare against PostgreSQL and analyze promotion coverage",
    )
    parser.add_argument("--query-dir", type=Path, default=Path("sql/queries"))
    args = parser.parse_args()
    database_url = os.environ.get("DATABASE_URL") if args.compare_postgres else None
    if args.compare_postgres and not database_url:
        parser.error("Set DATABASE_URL before comparing PostgreSQL results")
    print(
        analyze_snapshot(args.snapshot, args.output_dir, database_url, args.query_dir)
    )


if __name__ == "__main__":
    main()
