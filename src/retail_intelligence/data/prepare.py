"""Build a versioned Parquet snapshot and collect source quality measures."""

import csv
import hashlib
import json
import re
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as arrow_csv
import pyarrow.parquet as pq

from retail_intelligence.data.contract import OUTPUT_SCHEMAS, SOURCE_SCHEMAS

SNAPSHOT_FORMAT = 1
MONEY_COLUMNS = ("sales_value", "retail_disc", "coupon_disc", "coupon_match_disc")
RANGE_COLUMNS = ("day", "week_no", "start_day", "end_day", "quantity", *MONEY_COLUMNS)
CENT = Decimal("0.01")
MONEY_ROUNDOFF_LIMIT = Decimal("0.000000000001")


def _file_sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _read_money(column: pa.Array, field: pa.Field, path: Path) -> tuple[pa.Array, int]:
    ordinary = pc.match_substring_regex(column, r"^[+-]?\d+(?:\.\d{1,2})?$")
    unusual = pc.fill_null(pc.invert(ordinary), False)
    replacements = []
    adjusted = 0
    for text in pc.filter(column, unusual).to_pylist():
        try:
            value = Decimal(text)
            rounded = value.quantize(CENT)
        except InvalidOperation as error:
            raise ValueError(f"{path.name}: invalid money in {field.name}") from error
        if not value.is_finite() or abs(value - rounded) > MONEY_ROUNDOFF_LIMIT:
            raise ValueError(f"{path.name}: non-cent amount in {field.name}: {text}")
        adjusted += value != rounded
        replacements.append("0.00" if rounded.is_zero() else format(rounded, "f"))
    if replacements:
        column = pc.replace_with_mask(
            column, unusual, pa.array(replacements, type=pa.string())
        )
    return pc.cast(column, field.type), adjusted


def _batches(
    path: Path, schema: pa.Schema, money_adjustments: dict[str, int]
) -> Iterator[pa.RecordBatch]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        header = next(csv.reader(file), [])
    if [column.strip().lower() for column in header] != schema.names:
        raise ValueError(
            f"{path.name}: unexpected header {header!r}; expected {schema.names!r}"
        )

    with arrow_csv.open_csv(
        path,
        read_options=arrow_csv.ReadOptions(
            column_names=schema.names, skip_rows=1, block_size=8 * 1024 * 1024
        ),
        convert_options=arrow_csv.ConvertOptions(
            column_types={
                field.name: pa.string()
                if field.name in money_adjustments
                else field.type
                for field in schema
            },
            null_values=[""],
            strings_can_be_null=True,
        ),
    ) as reader:
        for batch in reader:
            columns = []
            for field, column in zip(schema, batch.columns, strict=True):
                if field.name in money_adjustments:
                    column, adjusted = _read_money(column, field, path)
                    money_adjustments[field.name] += adjusted
                elif pa.types.is_string(field.type):
                    trimmed = pc.utf8_trim_whitespace(column)
                    column = pc.if_else(pc.equal(trimmed, ""), None, trimmed)
                if not field.nullable and column.null_count:
                    raise ValueError(
                        f"{path.name}: required field {field.name} contains blanks"
                    )
                columns.append(column)
            yield pa.RecordBatch.from_arrays(columns, schema=schema)


def _transaction_metrics(batch: pa.RecordBatch) -> dict[str, int | Decimal]:
    quantity = batch["quantity"]
    sales = batch["sales_value"]
    zero_quantity = pc.equal(quantity, 0)
    zero_sales = pc.equal(sales, 0)
    return {
        **{f"{name}_sum": pc.sum(batch[name]).as_py() for name in MONEY_COLUMNS},
        "quantity_sum": pc.sum(quantity).as_py(),
        "negative_quantity_rows": pc.sum(pc.less(quantity, 0)).as_py(),
        "negative_sales_rows": pc.sum(pc.less(sales, 0)).as_py(),
        "zero_quantity_rows": pc.sum(zero_quantity).as_py(),
        "zero_sales_rows": pc.sum(zero_sales).as_py(),
        "zero_quantity_nonzero_sales_rows": pc.sum(
            pc.and_(zero_quantity, pc.invert(zero_sales))
        ).as_py(),
        "positive_retail_discount_rows": pc.sum(
            pc.greater(batch["retail_disc"], 0)
        ).as_py(),
    }


def _prepare_table(raw_dir: Path, stage: Path, name: str) -> dict:
    source_schema = SOURCE_SCHEMAS[name]
    output_schema = OUTPUT_SCHEMAS[name]
    missing = dict.fromkeys(source_schema.names, 0)
    money_adjustments = {
        name: 0 for name in MONEY_COLUMNS if name in source_schema.names
    }
    ranges = {}
    metrics: dict[str, int | Decimal] = {}
    source_rows = written_rows = 0
    coupon_batches = []

    with pq.ParquetWriter(
        stage / f"{name}.parquet", output_schema, compression="zstd"
    ) as writer:
        for batch in _batches(
            raw_dir / f"{name}.csv", source_schema, money_adjustments
        ):
            if not batch.num_rows:
                continue
            previous_rows = source_rows
            source_rows += batch.num_rows
            for field in source_schema:
                missing[field.name] += batch[field.name].null_count
                if field.name in RANGE_COLUMNS:
                    bounds = pc.min_max(batch[field.name]).as_py()
                    minimum, maximum = bounds["min"], bounds["max"]
                    if field.name in ranges:
                        previous_min, previous_max = ranges[field.name]
                        minimum = min(previous_min, minimum)
                        maximum = max(previous_max, maximum)
                    ranges[field.name] = (minimum, maximum)

            if name == "coupon":
                coupon_batches.append(batch)
                continue
            if name == "transaction_data":
                for metric, value in _transaction_metrics(batch).items():
                    metrics[metric] = metrics.get(metric, 0) + value
                line_ids = pa.array(
                    range(previous_rows + 1, source_rows + 1), type=pa.int64()
                )
                batch = pa.RecordBatch.from_arrays(
                    [*batch.columns, line_ids], schema=output_schema
                )

            writer.write_batch(batch)
            written_rows += batch.num_rows

        if coupon_batches:
            source = pa.Table.from_batches(coupon_batches).to_pandas()
            unique = source.drop_duplicates()
            mapping = pa.Table.from_pandas(
                unique, schema=output_schema, preserve_index=False
            )
            writer.write_table(mapping)
            written_rows = mapping.num_rows

    if source_rows == 0:
        raise ValueError(f"{name}.csv: no data records")
    return {
        "source_rows": source_rows,
        "parquet_rows": written_rows,
        "duplicate_rows_removed": source_rows - written_rows,
        "missing_by_column": missing,
        "currency_roundoff_adjustments": money_adjustments,
        "ranges": ranges,
        "transaction_metrics": metrics,
    }


def read_manifest(snapshot: Path, *, require_checksums: bool = False) -> dict:
    """Validate the snapshot contract and each Parquet file before reuse or loading."""
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    if (
        manifest["format"] != SNAPSHOT_FORMAT
        or manifest["snapshot_id"] != snapshot.name
    ):
        raise ValueError(f"Invalid snapshot manifest in {snapshot}")
    if set(manifest["tables"]) != set(OUTPUT_SCHEMAS):
        raise ValueError(f"Unexpected tables in {snapshot}")
    checksums = manifest.get("parquet_sha256")
    if "parquet_sha256" in manifest:
        if (
            not isinstance(checksums, dict)
            or set(checksums) != set(OUTPUT_SCHEMAS)
            or any(
                not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                for digest in checksums.values()
            )
        ):
            raise ValueError("Invalid Parquet checksum manifest")
    elif require_checksums:
        raise ValueError(
            "Snapshot has no Parquet checksums. Prepare it in a new output directory."
        )
    for name, schema in OUTPUT_SCHEMAS.items():
        path = snapshot / f"{name}.parquet"
        with pq.ParquetFile(path) as file:
            expected_rows = manifest["tables"][name]["parquet_rows"]
            if (
                not file.schema_arrow.equals(schema)
                or file.metadata.num_rows != expected_rows
            ):
                raise ValueError(f"Snapshot metadata disagrees with {name}.parquet")
        if checksums is not None and _file_sha256(path) != checksums[name]:
            raise ValueError(f"Parquet checksum disagrees with {name}.parquet")
    return manifest


def prepare_snapshot(raw_dir: Path, output_dir: Path) -> Path:
    """Prepare the eight CSVs without changing them, reusing an existing complete snapshot."""
    sources = {}
    source_stats = {}
    for name in SOURCE_SCHEMAS:
        path = raw_dir / f"{name}.csv"
        info = path.stat()
        source_stats[path] = (info.st_size, info.st_mtime_ns)
        sources[name] = {
            "filename": path.name,
            "bytes": info.st_size,
            "sha256": _file_sha256(path),
        }

    identity = {"format": SNAPSHOT_FORMAT, "sources": sources}
    snapshot_id = hashlib.sha256(
        json.dumps(identity, sort_keys=True).encode("utf-8")
    ).hexdigest()
    snapshot = output_dir / snapshot_id
    if snapshot.exists():
        read_manifest(snapshot)
        return snapshot

    output_dir.mkdir(parents=True, exist_ok=True)
    stage = output_dir / f".prepare-{uuid4().hex}"
    stage.mkdir()
    try:
        tables = {name: _prepare_table(raw_dir, stage, name) for name in SOURCE_SCHEMAS}
        for path, expected in source_stats.items():
            info = path.stat()
            if (info.st_size, info.st_mtime_ns) != expected:
                raise ValueError(f"Source changed during preparation: {path.name}")

        manifest = {
            **identity,
            "snapshot_id": snapshot_id,
            "tables": tables,
            "parquet_sha256": {
                name: _file_sha256(stage / f"{name}.parquet") for name in tables
            },
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, indent=2, default=str) + "\n", encoding="utf-8"
        )
        try:
            stage.rename(snapshot)
        except OSError:
            # A second run can finish the same immutable snapshot first.
            if not snapshot.is_dir():
                raise
            read_manifest(snapshot)
    finally:
        if stage.exists():
            for file in stage.iterdir():
                file.unlink()
            stage.rmdir()

    return snapshot
