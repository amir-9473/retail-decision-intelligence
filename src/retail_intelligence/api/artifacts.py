"""Resolve the snapshot and completed runs once per application startup."""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pandas as pd
import pyarrow.parquet as pq

from retail_intelligence.data.prepare import read_manifest

Domain = Literal["retail", "forecasting", "pricing", "customers", "growth"]
REQUIRED_TABLES: dict[Domain, tuple[str, ...]] = {
    "retail": ("kpis", "categories"),
    "forecasting": ("cohort", "forecasts", "weekly_panel", "metrics_by_product"),
    "pricing": (
        "screening",
        "weekly_prices",
        "elasticity_profiles",
        "elasticity_estimates",
        "promotion_summary",
    ),
    "customers": (
        "rfm_profiles",
        "kmeans_profiles",
        "customer_scores",
        "churn_metrics",
        "revenue_metrics",
    ),
    "growth": (
        "cohort_retention",
        "period_activity",
        "cohort_repeat_28d",
        "basket_rules",
        "campaign_summary",
        "campaign_windows",
        "campaign_paired_changes",
    ),
}
SUMMARY_KEYS: dict[Domain, tuple[str, ...]] = {
    "retail": ("products_in_catalog", "products_with_observed_sales_lines"),
    "forecasting": ("selected_model", "forecast_target"),
    "pricing": ("price_basis",),
    "customers": ("configuration", "latest_cutoff", "churn", "revenue"),
    "growth": (),
}


class ArtifactUnavailable(Exception):
    """A configured snapshot or offline output cannot serve a request."""


@dataclass(frozen=True)
class Run:
    directory: Path
    run_id: str
    summary: dict


class ArtifactStore:
    def __init__(
        self,
        data_root: Path,
        artifact_root: Path,
        *,
        snapshot_id: str | None = None,
        run_ids: dict[Domain, str] | None = None,
        analytics_mode: str = "parquet",
        expose_household_rows: bool = False,
    ) -> None:
        self.expose_household_rows = expose_household_rows
        self.snapshot: Path | None = None
        self.snapshot_error = ""
        self.runs: dict[Domain, Run] = {}
        self.run_errors: dict[Domain, str] = {}
        try:
            self.snapshot = self._find_snapshot(data_root, snapshot_id)
        except ArtifactUnavailable as error:
            self.snapshot_error = str(error)
            return
        for domain in REQUIRED_TABLES:
            try:
                root = artifact_root / domain / self.snapshot.name
                self.runs[domain] = self._find_run(
                    root, domain, (run_ids or {}).get(domain), analytics_mode
                )
            except ArtifactUnavailable as error:
                self.run_errors[domain] = str(error)

    @classmethod
    def from_environment(cls) -> "ArtifactStore":
        pins = {}
        for domain in REQUIRED_TABLES:
            if domain != "retail" and (
                pin := os.getenv(f"RETAIL_{domain.upper()}_RUN_ID")
            ):
                pins[domain] = pin
        return cls(
            Path(os.getenv("RETAIL_DATA_ROOT", "data/processed")),
            Path(os.getenv("RETAIL_ARTIFACT_ROOT", "artifacts")),
            snapshot_id=os.getenv("RETAIL_SNAPSHOT_ID") or None,
            run_ids=pins,
            analytics_mode=os.getenv("RETAIL_ANALYTICS_MODE", "parquet"),
            expose_household_rows=os.getenv("RETAIL_EXPOSE_HOUSEHOLD_ROWS") == "true",
        )

    @staticmethod
    def _find_snapshot(root: Path, snapshot_id: str | None) -> Path:
        try:
            if snapshot_id is None:
                candidates = [
                    path
                    for path in root.glob("*")
                    if re.fullmatch(r"[a-f0-9]{64}", path.name)
                    and (path / "manifest.json").is_file()
                ]
                if len(candidates) != 1:
                    raise ArtifactUnavailable(
                        "Expected one prepared snapshot. Run data prepare or set RETAIL_SNAPSHOT_ID."
                    )
                snapshot_id = candidates[0].name
            if not re.fullmatch(r"[a-f0-9]{64}", snapshot_id):
                raise ArtifactUnavailable(
                    "RETAIL_SNAPSHOT_ID must be a 64-digit lowercase hex ID."
                )
            path = root / snapshot_id
            read_manifest(path)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ArtifactUnavailable(
                "The prepared snapshot is missing or invalid. Check RETAIL_DATA_ROOT and run data prepare."
            ) from error
        return path

    @staticmethod
    def _find_run(
        root: Path, domain: Domain, pin: str | None, analytics_mode: str
    ) -> Run:
        if domain == "retail":
            if analytics_mode not in ("parquet", "postgres"):
                raise ArtifactUnavailable(
                    "RETAIL_ANALYTICS_MODE must be parquet or postgres."
                )
            candidates = [(root / analytics_mode, analytics_mode)]
        elif pin is not None:
            if not re.fullmatch(r"[a-f0-9]{32}", pin):
                raise ArtifactUnavailable(
                    f"RETAIL_{domain.upper()}_RUN_ID must be a 32-digit lowercase hex ID."
                )
            candidates = [(root / pin, pin)]
        else:
            try:
                candidates = sorted(
                    (
                        (path, path.name)
                        for path in root.iterdir()
                        if re.fullmatch(r"[a-f0-9]{32}", path.name)
                        and (path / "summary.json").is_file()
                    ),
                    key=lambda item: (
                        (item[0] / "summary.json").stat().st_mtime_ns,
                        item[1],
                    ),
                    reverse=True,
                )
            except OSError:
                candidates = []
            if domain == "forecasting":
                candidates.append((root, "legacy"))
        for path, run_id in candidates:
            try:
                metadata = json.loads(
                    (path / "summary.json").read_text(encoding="utf-8")
                )
                if (
                    not isinstance(metadata, dict)
                    or metadata.get("snapshot_id") != root.name
                    or not all(key in metadata for key in SUMMARY_KEYS[domain])
                ):
                    continue
                if domain == "customers":
                    int(metadata["configuration"]["inactivity_days"])
                    int(metadata["configuration"]["revenue_days"])
                    for key in ("churn", "revenue"):
                        if not isinstance(metadata[key]["selected_model"], str):
                            raise ValueError("Invalid selected customer model")
                for name in REQUIRED_TABLES[domain]:
                    with pq.ParquetFile(path / f"{name}.parquet"):
                        pass
                if domain == "forecasting" and metadata.get("interval_method"):
                    with pq.ParquetFile(
                        path / "forecast_intervals.parquet"
                    ) as intervals:
                        if not {
                            "product_id",
                            "target_week",
                            "horizon",
                            "p10",
                            "p50",
                            "p90",
                        }.issubset(intervals.schema_arrow.names):
                            raise ValueError("Invalid forecast interval schema")
            except (OSError, ValueError, KeyError, TypeError):
                continue
            return Run(path, run_id, metadata)
        raise ArtifactUnavailable(
            f"No complete {domain} run matches the prepared snapshot. Check the configured run or run offline processing."
        )

    def require_snapshot(self) -> Path:
        if self.snapshot is None:
            raise ArtifactUnavailable(self.snapshot_error)
        return self.snapshot

    def require_run(self, domain: Domain) -> Run:
        self.require_snapshot()
        if domain not in self.runs:
            raise ArtifactUnavailable(self.run_errors[domain])
        return self.runs[domain]

    def table(
        self,
        domain: Domain | None,
        name: str,
        *,
        columns: list[str] | None = None,
        filters: list[tuple] | None = None,
    ) -> pd.DataFrame:
        path = (
            self.require_run(domain).directory
            if domain is not None
            else self.require_snapshot()
        )
        try:
            return pd.read_parquet(
                path / f"{name}.parquet", columns=columns, filters=filters
            )
        except (OSError, ValueError, TypeError) as error:
            raise ArtifactUnavailable(
                f"Cannot read {name}.parquet. Check the prepared files and restart the API."
            ) from error
