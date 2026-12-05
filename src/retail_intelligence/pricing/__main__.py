"""Run pricing analytics or evaluate a single hypothetical price scenario."""

import argparse
import json
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

from retail_intelligence.pricing.scenario import ScenarioRequest, simulate_price


def _decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation as error:
        raise argparse.ArgumentTypeError("Enter a decimal number") from error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fit = commands.add_parser(
        "fit", help="Estimate historical price associations from a Parquet snapshot"
    )
    fit.add_argument("snapshot", type=Path)
    fit.add_argument("--output-dir", type=Path, default=Path("artifacts/pricing"))
    fit.add_argument("--threads", type=int, default=2)
    fit.add_argument("--max-products", type=int, default=12)
    simulate = commands.add_parser(
        "simulate", help="Run a constrained, observational price scenario"
    )
    simulate.add_argument("profiles", type=Path)
    simulate.add_argument("--product-id", type=int, required=True)
    simulate.add_argument("--current-price", type=_decimal, required=True)
    simulate.add_argument("--min-price", type=_decimal, required=True)
    simulate.add_argument("--max-price", type=_decimal, required=True)
    simulate.add_argument("--unit-cost", type=_decimal, required=True)
    simulate.add_argument("--max-change-pct", type=_decimal, required=True)
    simulate.add_argument("--min-margin-pct", type=_decimal, required=True)
    simulate.add_argument(
        "--objective", choices=("gross_profit", "revenue"), default="gross_profit"
    )
    args = parser.parse_args()

    if args.command == "fit":
        if args.threads < 1:
            fit.error("threads must be positive")
        os.environ["OPENBLAS_NUM_THREADS"] = str(args.threads)
        os.environ["OMP_NUM_THREADS"] = str(args.threads)
        from retail_intelligence.pricing.panel import PricingConfig
        from retail_intelligence.pricing.pipeline import run_pricing

        print(
            run_pricing(
                args.snapshot,
                args.output_dir,
                PricingConfig(max_products=args.max_products),
            )
        )
        return

    import pandas as pd

    try:
        request = ScenarioRequest(
            args.product_id,
            args.current_price,
            args.min_price,
            args.max_price,
            args.unit_cost,
            args.max_change_pct / 100,
            args.min_margin_pct / 100,
            args.objective,
        )
    except (ValueError, InvalidOperation) as error:
        simulate.error(str(error))
    profiles = pd.read_parquet(args.profiles)
    matched = profiles.loc[profiles["product_id"].eq(request.product_id)]
    if len(matched) > 1:
        simulate.error("The artifact contains duplicate profiles for this product")
    profile = None if matched.empty else matched.iloc[0].to_dict()
    print(
        json.dumps(
            simulate_price(request, profile),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
