"""Command-line entry point for Complete Journey data engineering."""

import argparse
import json
import os
from pathlib import Path

from retail_intelligence.data.postgres import load_snapshot
from retail_intelligence.data.prepare import prepare_snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser(
        "prepare", help="Validate CSVs and write a Parquet snapshot"
    )
    prepare.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    prepare.add_argument("--output-dir", type=Path, default=Path("data/processed"))
    load = commands.add_parser(
        "load", help="Load and reconcile a snapshot in PostgreSQL"
    )
    load.add_argument("snapshot", type=Path)
    load.add_argument("--schema", type=Path, default=Path("sql/schema.sql"))
    args = parser.parse_args()

    if args.command == "prepare":
        print(prepare_snapshot(args.raw_dir, args.output_dir))
        return

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        parser.error("Set DATABASE_URL before loading PostgreSQL")
    result = load_snapshot(args.snapshot, database_url, args.schema)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
