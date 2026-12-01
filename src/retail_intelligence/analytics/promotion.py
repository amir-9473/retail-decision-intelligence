"""Read recorded store-week promotion flags without duplicating sales rows."""

from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq


def store_week_promotions(
    snapshot: Path, product_ids: list[int], start: int, end: int
) -> pd.DataFrame:
    records = pq.read_table(
        snapshot / "causal_data.parquet",
        columns=["product_id", "store_id", "week_no", "display", "mailer"],
        filters=[
            ("product_id", "in", product_ids),
            ("week_no", ">=", start),
            ("week_no", "<=", end),
        ],
    ).to_pandas()
    flags = records.assign(
        display=records["display"].ne("0"), mailer=records["mailer"].ne("0")
    )
    return flags.groupby(["product_id", "week_no", "store_id"])[
        ["display", "mailer"]
    ].any()
