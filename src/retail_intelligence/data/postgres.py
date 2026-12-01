"""Load a prepared snapshot with PostgreSQL COPY and verify it before committing."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.csv as arrow_csv
import pyarrow.parquet as pq
from psycopg import sql
from sqlalchemy import Connection, create_engine
from sqlalchemy.engine import make_url

from retail_intelligence.data.contract import OUTPUT_SCHEMAS
from retail_intelligence.data.prepare import MONEY_COLUMNS, read_manifest


def _copy_table(connection: Connection, snapshot: Path, table: str) -> None:
    columns = sql.SQL(", ").join(
        sql.Identifier(name) for name in OUTPUT_SCHEMAS[table].names
    )
    query = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV)").format(
        sql.Identifier("retail", table), columns
    )
    options = arrow_csv.WriteOptions(include_header=False)
    driver = connection.connection.driver_connection
    with (
        driver.cursor() as cursor,
        pq.ParquetFile(snapshot / f"{table}.parquet") as file,
    ):
        for batch in file.iter_batches(batch_size=250_000):
            output = pa.BufferOutputStream()
            arrow_csv.write_csv(batch, output, write_options=options)
            with cursor.copy(query) as copy:
                copy.write(output.getvalue().to_pybytes())


def _audit(connection: Connection, manifest: dict) -> dict:
    counts = {}
    for table in OUTPUT_SCHEMAS:
        count = connection.exec_driver_sql(
            f"SELECT count(*) FROM retail.{table}"
        ).scalar_one()
        if count != manifest["tables"][table]["parquet_rows"]:
            raise ValueError(f"PostgreSQL row count disagrees with Parquet for {table}")
        counts[table] = count

    totals = (
        connection.exec_driver_sql(
            """
        SELECT sum(sales_value) AS sales_value_sum, sum(quantity) AS quantity_sum,
               sum(retail_disc) AS retail_disc_sum, sum(coupon_disc) AS coupon_disc_sum,
               sum(coupon_match_disc) AS coupon_match_disc_sum,
               count(DISTINCT basket_id) AS baskets, count(DISTINCT household_key) AS households,
               count(DISTINCT store_id) AS transaction_stores,
               count(*) - count(DISTINCT (basket_id, product_id)) AS repeated_basket_products,
               percentile_disc(ARRAY[0.5, 0.95, 0.99, 0.999])
                   WITHIN GROUP (ORDER BY quantity) AS quantity_percentiles,
               percentile_disc(ARRAY[0.5, 0.95, 0.99, 0.999])
                   WITHIN GROUP (ORDER BY sales_value) AS sales_value_percentiles
        FROM retail.transaction_data
        """
        )
        .mappings()
        .one()
    )
    source = manifest["tables"]["transaction_data"]["transaction_metrics"]
    for name in (*MONEY_COLUMNS, "quantity"):
        metric = f"{name}_sum"
        if totals[metric] != Decimal(source[metric]):
            raise ValueError(f"PostgreSQL aggregate disagrees with source for {metric}")

    joined = (
        connection.exec_driver_sql(
            """
        SELECT count(*) AS rows, sum(t.sales_value) AS sales_value_sum,
               sum(t.quantity) AS quantity_sum,
               count(*) FILTER (WHERE d.household_key IS NULL) AS rows_without_demographics,
               count(*) FILTER (WHERE c.source_records = 0) AS rows_without_promotion_record,
               sum(greatest(c.source_records - 1, 0))::bigint AS extra_rows_from_raw_promotion_join,
               sum(t.sales_value * greatest(c.source_records - 1, 0))
                   AS extra_sales_from_raw_promotion_join
        FROM retail.transaction_data AS t
        LEFT JOIN retail.product AS p USING (product_id)
        LEFT JOIN retail.hh_demographic AS d USING (household_key)
        LEFT JOIN LATERAL (
            SELECT count(*) AS source_records FROM retail.causal_data AS promo
            WHERE promo.product_id = t.product_id AND promo.store_id = t.store_id
                AND promo.week_no = t.week_no
        ) AS c ON true
        """
        )
        .mappings()
        .one()
    )
    if (
        joined["rows"] != counts["transaction_data"]
        or joined["sales_value_sum"] != totals["sales_value_sum"]
        or joined["quantity_sum"] != totals["quantity_sum"]
    ):
        raise ValueError(
            "Transaction counts or financial totals changed after dimension joins"
        )

    relationships = (
        connection.exec_driver_sql(
            """
        WITH observed_households AS (
            SELECT DISTINCT household_key FROM retail.transaction_data
        ), observed_stores AS (
            SELECT DISTINCT store_id FROM retail.transaction_data
        )
        SELECT
            (SELECT count(*) FROM retail.hh_demographic AS d
             WHERE NOT EXISTS (SELECT FROM observed_households AS h
                               WHERE h.household_key = d.household_key))
                AS demographic_households_without_transactions,
            (SELECT count(*) FROM retail.campaign_table AS a
             WHERE NOT EXISTS (SELECT FROM observed_households AS h
                               WHERE h.household_key = a.household_key))
                AS campaign_rows_without_household_transactions,
            (SELECT count(*) FROM retail.campaign_table AS a
             JOIN retail.campaign_desc AS c USING (campaign)
             WHERE a.description <> c.description) AS inconsistent_campaign_types,
            (SELECT count(*) FROM retail.coupon_redempt AS r
             WHERE NOT EXISTS (SELECT FROM retail.coupon AS c
                               WHERE c.campaign = r.campaign AND c.coupon_upc = r.coupon_upc))
                AS redemptions_without_coupon_mapping,
            (SELECT count(*) FROM retail.coupon_redempt AS r
             JOIN retail.campaign_desc AS c USING (campaign)
             WHERE r.day NOT BETWEEN c.start_day AND c.end_day) AS redemptions_outside_campaign,
            (SELECT count(*) FROM (SELECT DISTINCT store_id FROM retail.causal_data) AS c
             WHERE NOT EXISTS (SELECT FROM observed_stores AS t WHERE t.store_id = c.store_id))
                AS promotion_stores_without_transactions
        """
        )
        .mappings()
        .one()
    )

    return {
        "table_rows": counts,
        "transactions": dict(totals),
        "transaction_joins": dict(joined),
        "relationships": dict(relationships),
    }


def load_snapshot(
    snapshot: Path, database_url: str, schema_path: Path
) -> dict[str, Any]:
    """Publish one dataset atomically, making subsequent loads of that version a no-op."""
    manifest = read_manifest(snapshot)
    snapshot_id = manifest["snapshot_id"]
    url = make_url(database_url)
    if url.drivername not in {"postgresql", "postgresql+psycopg"}:
        raise ValueError("DATABASE_URL must use postgresql:// or postgresql+psycopg://")
    engine = create_engine(url.set(drivername="postgresql+psycopg"))
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(917514, 1)")
            connection.exec_driver_sql(
                schema_path.read_text(encoding="utf-8"),
                execution_options={"no_parameters": True},
            )
            existing = (
                connection.exec_driver_sql(
                    "SELECT snapshot_id, audit FROM retail.dataset_load"
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if existing["snapshot_id"] != snapshot_id:
                    raise ValueError(
                        "This database holds a different snapshot; use a new database"
                    )
                return {
                    "snapshot_id": snapshot_id,
                    "status": "already_loaded",
                    "audit": existing["audit"],
                }

            for table in OUTPUT_SCHEMAS:
                has_rows = connection.exec_driver_sql(
                    f"SELECT EXISTS (SELECT FROM retail.{table})"
                ).scalar_one()
                if has_rows:
                    raise ValueError(
                        f"retail.{table} already contains rows without a load record"
                    )
                _copy_table(connection, snapshot, table)
                connection.exec_driver_sql(f"ANALYZE retail.{table}")

            audit_json = json.dumps(_audit(connection, manifest), default=str)
            connection.exec_driver_sql(
                "INSERT INTO retail.dataset_load (snapshot_id, audit) VALUES (%s, %s::jsonb)",
                (snapshot_id, audit_json),
            )
            return {
                "snapshot_id": snapshot_id,
                "status": "loaded",
                "audit": json.loads(audit_json),
            }
    finally:
        engine.dispose()
