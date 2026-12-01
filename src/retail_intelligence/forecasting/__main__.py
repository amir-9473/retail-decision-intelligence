"""Run the weekly forecast benchmark and refit from the repository root."""

import argparse
from pathlib import Path

from retail_intelligence.forecasting.panel import ForecastConfig
from retail_intelligence.forecasting.pipeline import run_forecasting


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("artifacts/forecasting")
    )
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--max-products", type=int, default=60)
    args = parser.parse_args()
    print(
        run_forecasting(
            args.snapshot,
            args.output_dir,
            ForecastConfig(threads=args.threads, max_products=args.max_products),
        )
    )


if __name__ == "__main__":
    main()
