import csv
import json
import os
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from retail_intelligence.data.contract import SOURCE_SCHEMAS
from retail_intelligence.data.postgres import load_snapshot
from retail_intelligence.data.prepare import prepare_snapshot, read_manifest


@pytest.fixture
def raw_dir(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    raw.mkdir()
    rows = {
        "product": [[101, 2, "GROCERY", "National", "SNACK", "NUTS", " "]],
        "hh_demographic": [
            ["Group1", "X", "Level1", "Unknown", "Group1", "Group1", "0", 1]
        ],
        "campaign_desc": [["TypeA", 7, 1, 21]],
        "campaign_table": [["TypeA", 1, 7]],
        "coupon": [["0000123", 101, 7], ["0000123", 101, 7]],
        "coupon_redempt": [[1, 3, "0000123", 7]],
        "transaction_data": [
            [1, 26984851472, 3, 101, 2, "2.89", 3, 0, 1631, 1, "-0.55", "-0.45"],
            [1, 26984851473, 4, 101, 0, "0.01", 3, "-4.44089E-16", 1640, 1, 0, 0],
            [1, 26984851474, 5, 101, -1, "-1.00", 3, 0, 1645, 1, 0, 0],
        ],
        "causal_data": [[101, 3, 1, "0", "A"], [101, 3, 1, "1", "0"]],
    }
    for table, records in rows.items():
        with (raw / f"{table}.csv").open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([name.upper() for name in SOURCE_SCHEMAS[table].names])
            writer.writerows(records)
    return raw


def test_prepare_preserves_exact_amounts_and_reuses_snapshot(
    raw_dir: Path, tmp_path: Path
) -> None:
    output = tmp_path / "processed"
    original = (raw_dir / "coupon.csv").read_bytes()
    snapshot = prepare_snapshot(raw_dir, output)
    manifest = read_manifest(snapshot)
    assert prepare_snapshot(raw_dir, output) == snapshot
    assert list(output.iterdir()) == [snapshot]
    assert (raw_dir / "coupon.csv").read_bytes() == original
    coupon = manifest["tables"]["coupon"]
    assert (
        coupon["source_rows"],
        coupon["parquet_rows"],
        coupon["duplicate_rows_removed"],
    ) == (2, 1, 1)
    assert pq.read_table(snapshot / "coupon.parquet")["coupon_upc"].to_pylist() == [
        "0000123"
    ]
    assert (
        pq.read_table(snapshot / "product.parquet")["curr_size_of_product"].null_count
        == 1
    )

    transactions = pq.read_table(snapshot / "transaction_data.parquet")
    assert transactions["source_row_id"].to_pylist() == [1, 2, 3]
    assert transactions["sales_value"].to_pylist() == [
        Decimal("2.89"),
        Decimal("0.01"),
        Decimal("-1.00"),
    ]
    metrics = manifest["tables"]["transaction_data"]["transaction_metrics"]
    assert metrics["sales_value_sum"] == "1.90"
    assert (
        manifest["tables"]["transaction_data"]["currency_roundoff_adjustments"][
            "retail_disc"
        ]
        == 1
    )
    assert metrics["zero_quantity_nonzero_sales_rows"] == 1
    assert metrics["negative_quantity_rows"] == metrics["negative_sales_rows"] == 1


def test_invalid_header_does_not_publish_snapshot(
    raw_dir: Path, tmp_path: Path
) -> None:
    (raw_dir / "causal_data.csv").write_text("wrong_header\n101\n", encoding="utf-8")
    output = tmp_path / "processed"

    with pytest.raises(ValueError, match="causal_data.csv: unexpected header"):
        prepare_snapshot(raw_dir, output)

    assert not list(output.iterdir())


def test_snapshot_integrity_and_legacy_support(raw_dir: Path, tmp_path: Path) -> None:
    snapshot = prepare_snapshot(raw_dir, tmp_path / "processed")
    manifest_path = snapshot / "manifest.json"
    manifest = read_manifest(snapshot, require_checksums=True)
    assert set(manifest["parquet_sha256"]) == set(SOURCE_SCHEMAS)
    product = snapshot / "product.parquet"
    table = pq.read_table(product)
    rows = table.to_pylist()
    rows[0]["brand"] = "Changed"
    pq.write_table(pa.Table.from_pylist(rows, schema=table.schema), product)
    with pytest.raises(ValueError, match="checksum disagrees with product"):
        read_manifest(snapshot)
    del manifest["parquet_sha256"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert read_manifest(snapshot)["snapshot_id"] == snapshot.name
    with pytest.raises(ValueError, match="no Parquet checksums"):
        read_manifest(snapshot, require_checksums=True)


def test_real_fraction_of_a_cent_is_rejected(raw_dir: Path, tmp_path: Path) -> None:
    csv_path = raw_dir / "transaction_data.csv"
    data = csv_path.read_text(encoding="utf-8").replace("2.89", "2.895")
    csv_path.write_text(data, encoding="utf-8")

    with pytest.raises(ValueError, match="non-cent amount in sales_value"):
        prepare_snapshot(raw_dir, tmp_path / "processed")


def test_postgres_reconciliation_rollback_and_rerun(
    raw_dir: Path, tmp_path: Path
) -> None:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to an empty PostgreSQL test database")
    snapshot = prepare_snapshot(raw_dir, tmp_path / "processed")
    schema = Path(__file__).resolve().parents[1] / "sql" / "schema.sql"
    engine = create_engine(make_url(database_url).set(drivername="postgresql+psycopg"))
    try:
        with engine.connect() as connection:
            assert (
                connection.exec_driver_sql("SELECT to_regnamespace('retail')").scalar()
                is None
            )
        manifest_path = snapshot / "manifest.json"
        original = manifest_path.read_text(encoding="utf-8")
        changed = json.loads(original)
        changed["tables"]["transaction_data"]["transaction_metrics"][
            "sales_value_sum"
        ] = "0.00"
        manifest_path.write_text(json.dumps(changed), encoding="utf-8")

        with pytest.raises(ValueError, match="sales_value_sum"):
            load_snapshot(snapshot, database_url, schema)

        with engine.connect() as connection:
            assert (
                connection.exec_driver_sql("SELECT to_regnamespace('retail')").scalar()
                is None
            )
        manifest_path.write_text(original, encoding="utf-8")
        first = load_snapshot(snapshot, database_url, schema)
        second = load_snapshot(snapshot, database_url, schema)
        assert first["status"] == "loaded"
        assert second["status"] == "already_loaded"
        assert first["audit"] == second["audit"]
        assert (
            first["audit"]["transaction_joins"]["extra_rows_from_raw_promotion_join"]
            == 3
        )

        with engine.connect() as connection:
            assert (
                connection.exec_driver_sql(
                    "SELECT count(*) FROM retail.transaction_data"
                ).scalar_one()
                == 3
            )
            paid, shelf, price = connection.exec_driver_sql(
                "SELECT customer_paid, regular_shelf_value, regular_shelf_price_per_unit "
                "FROM retail.transaction_financials WHERE source_row_id = 1"
            ).one()
            assert (paid, shelf, price) == (
                Decimal("2.34"),
                Decimal("3.34"),
                Decimal("1.67"),
            )
            assert (
                connection.exec_driver_sql(
                    "SELECT customer_paid_per_unit FROM retail.transaction_financials WHERE quantity = 0"
                ).scalar_one()
                is None
            )
    finally:
        engine.dispose()
