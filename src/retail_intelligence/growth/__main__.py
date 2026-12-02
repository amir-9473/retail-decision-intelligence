"""Run growth analytics from a validated local Parquet snapshot."""

import argparse
from pathlib import Path

from retail_intelligence.growth.pipeline import run_growth_analysis


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/growth"))
    parser.add_argument("--max-products", type=int, default=100)
    parser.add_argument("--min-support", type=float, default=0.002)
    parser.add_argument("--min-confidence", type=float, default=0.10)
    parser.add_argument("--min-lift", type=float, default=1.20)
    args = parser.parse_args()
    print(
        run_growth_analysis(
            args.snapshot,
            args.output_dir,
            max_products=args.max_products,
            min_support=args.min_support,
            min_confidence=args.min_confidence,
            min_lift=args.min_lift,
        )
    )


if __name__ == "__main__":
    main()
