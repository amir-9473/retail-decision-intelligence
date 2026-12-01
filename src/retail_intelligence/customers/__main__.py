"""Run the household analytics pipeline from a validated local snapshot."""

import argparse
import os
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/customers"))
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    if args.threads < 1:
        parser.error("threads must be positive")
    os.environ["OPENBLAS_NUM_THREADS"] = str(args.threads)
    os.environ["OMP_NUM_THREADS"] = str(args.threads)
    from retail_intelligence.customers.households import CustomerConfig
    from retail_intelligence.customers.pipeline import run_customer_analysis

    print(
        run_customer_analysis(
            args.snapshot, args.output_dir, CustomerConfig(threads=args.threads)
        )
    )


if __name__ == "__main__":
    main()
