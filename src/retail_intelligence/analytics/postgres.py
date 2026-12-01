"""Independent PostgreSQL calculations and reconciliation with Python."""

from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from retail_intelligence.analytics.metrics import RATIO_COLUMNS

BREAKDOWN_KEYS = {
    "products": ["product_id"],
    "categories": ["department", "commodity_desc"],
    "stores": ["store_id"],
}
BREAKDOWN_TOTALS = ["sales_revenue_cents", "sales_quantity", "lines"]


def reconcile_kpis(python: pd.DataFrame, sql: pd.DataFrame) -> int:
    """Require exact cents and counts, and compare floating ratios with tolerance."""
    keys = ["grain", "period"]
    left = python.sort_values(keys).reset_index(drop=True)
    right = sql.sort_values(keys).reset_index(drop=True)
    exact = [column for column in left if column not in RATIO_COLUMNS]
    pd.testing.assert_frame_equal(
        left[exact], right[exact], check_dtype=False, check_exact=True
    )
    pd.testing.assert_frame_equal(
        left[RATIO_COLUMNS],
        right[RATIO_COLUMNS],
        check_dtype=False,
        check_exact=False,
        rtol=1e-12,
        atol=1e-12,
    )
    return len(left)


def _reconcile_breakdowns(
    python: dict[str, pd.DataFrame], sql: pd.DataFrame
) -> dict[str, int]:
    counts = {}
    for grain, keys in BREAKDOWN_KEYS.items():
        columns = [*keys, *BREAKDOWN_TOTALS]
        left = python[grain][columns].copy()
        right = sql.loc[sql["grain"].eq(grain), columns].copy()
        for key in keys:
            dtype = "int64" if key.endswith("_id") else "string"
            left[key] = left[key].astype(dtype)
            right[key] = right[key].astype(dtype)
        pd.testing.assert_frame_equal(
            left.sort_values(keys).reset_index(drop=True),
            right.sort_values(keys).reset_index(drop=True),
            check_dtype=False,
            check_exact=True,
        )
        counts[grain] = len(left)
    return counts


def compare_postgres(
    database_url: str,
    snapshot_id: str,
    query_dir: Path,
    kpis: pd.DataFrame,
    breakdowns: dict[str, pd.DataFrame],
) -> tuple[dict, pd.DataFrame]:
    """Run the SQL suite read-only against the registered version of the snapshot."""
    url = make_url(database_url)
    if url.drivername not in {"postgresql", "postgresql+psycopg"}:
        raise ValueError("DATABASE_URL must use postgresql:// or postgresql+psycopg://")
    engine = create_engine(
        url.set(drivername="postgresql+psycopg"), isolation_level="REPEATABLE READ"
    )
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            registered = connection.exec_driver_sql(
                "SELECT snapshot_id FROM retail.dataset_load"
            ).scalar_one_or_none()
            if registered != snapshot_id:
                raise ValueError(
                    "PostgreSQL and Parquet must contain the same Complete Journey snapshot"
                )
            sql = {
                name: pd.read_sql_query(
                    text(
                        (query_dir / f"retail_{name}.sql").read_text(encoding="utf-8")
                    ),
                    connection,
                )
                for name in ("kpis", "sales", "promotions")
            }
    finally:
        engine.dispose()

    kpi_rows = reconcile_kpis(kpis, sql["kpis"])
    grouped_rows = _reconcile_breakdowns(breakdowns, sql["sales"])
    full = kpis.loc[kpis["grain"].eq("all")].iloc[0]
    promotions = sql["promotions"]
    for column in [*BREAKDOWN_TOTALS, "customer_paid_cents", "regular_shelf_cents"]:
        if int(promotions[column].sum()) != int(full[column]):
            raise ValueError(f"Promotion coverage does not reconcile for {column}")
    return {"kpi_rows": kpi_rows, "sales_breakdown_rows": grouped_rows}, promotions
