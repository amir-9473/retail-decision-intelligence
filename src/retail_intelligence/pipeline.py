"""Run or validate the offline retail pipeline from a single entry point."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from retail_intelligence.api.artifacts import ArtifactStore
from retail_intelligence.data.prepare import read_manifest

JOBS = {
    "retail": ("analytics",),
    "forecasting": ("forecasting",),
    "pricing": ("pricing", "fit"),
    "customers": ("customers",),
    "growth": ("growth",),
}


def capture_stage(module: tuple[str, ...], *arguments: str) -> Path:
    command = [sys.executable, "-m", f"retail_intelligence.{module[0]}"]
    print(f"Running {'.'.join(module)}", file=sys.stderr, flush=True)
    result = subprocess.run(
        [*command, *module[1:], *arguments],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
    )
    lines = result.stdout.splitlines()
    if not lines or not Path(lines[-1]).is_dir():
        raise ValueError(f"{module[0]} did not report an output directory.")
    return Path(lines[-1])


def validate(
    data_root: Path,
    artifact_root: Path,
    snapshot_id: str | None,
    require_checksums: bool,
) -> dict:
    store = ArtifactStore(data_root, artifact_root, snapshot_id=snapshot_id)
    if store.snapshot is None:
        raise ValueError(store.snapshot_error)
    if store.run_errors:
        details = "; ".join(
            f"{domain}: {error}" for domain, error in store.run_errors.items()
        )
        raise ValueError(details)
    read_manifest(store.snapshot, require_checksums=require_checksums)
    return {
        "snapshot_id": store.snapshot.name,
        "run_ids": {domain: run.run_id for domain, run in store.runs.items()},
        "data_root": str(data_root),
        "artifact_root": str(artifact_root),
    }


def run_pipeline(work_dir: Path, raw_dir: Path, threads: int) -> dict:
    work_dir.mkdir(parents=True, exist_ok=False)
    processed = work_dir / "processed"
    artifacts = work_dir / "artifacts"
    snapshot = capture_stage(
        ("data", "prepare"),
        "--raw-dir",
        str(raw_dir),
        "--output-dir",
        str(processed),
    )
    read_manifest(snapshot, require_checksums=True)
    for domain, module in JOBS.items():
        options = ["--output-dir", str(artifacts / domain)]
        if domain in {"forecasting", "pricing", "customers"}:
            options.extend(["--threads", str(threads)])
        capture_stage(module, str(snapshot), *options)
    metadata = validate(processed, artifacts, snapshot.name, require_checksums=True)
    (work_dir / "run.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )
    return metadata


def positive_threads(value: str) -> int:
    if re.fullmatch(r"[1-9][0-9]*", value) is None:
        raise argparse.ArgumentTypeError("threads must be a positive integer")
    return int(value)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Prepare data and run all five offline jobs")
    run.add_argument("--work-dir", required=True, type=Path)
    run.add_argument("--raw-dir", default=Path("data/raw"), type=Path)
    run.add_argument("--threads", default=2, type=positive_threads)
    check = commands.add_parser(
        "verify", help="Validate prepared data and artifact schemas"
    )
    check.add_argument("--data-root", default=Path("data/processed"), type=Path)
    check.add_argument("--artifact-root", default=Path("artifacts"), type=Path)
    check.add_argument("--snapshot-id")
    check.add_argument("--require-checksums", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "run":
            metadata = run_pipeline(args.work_dir, args.raw_dir, args.threads)
        else:
            metadata = validate(
                args.data_root,
                args.artifact_root,
                args.snapshot_id,
                args.require_checksums,
            )
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"Pipeline stage exited with status {error.returncode}.\n")
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Pipeline validation failed: {error}\n")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
