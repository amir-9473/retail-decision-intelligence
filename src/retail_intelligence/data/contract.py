"""Typed columns from the inspected Complete Journey CSV release."""

import pyarrow as pa

INT = pa.int32()
BIGINT = pa.int64()
TEXT = pa.string()
MONEY = pa.decimal128(12, 2)


def _schema(
    columns: dict[str, pa.DataType], *, nullable: tuple[str, ...] = ()
) -> pa.Schema:
    return pa.schema(
        [
            pa.field(name, dtype, nullable=name in nullable)
            for name, dtype in columns.items()
        ]
    )


# Small parent tables precede tables that reference them in PostgreSQL.
SOURCE_SCHEMAS = {
    "product": _schema(
        {
            "product_id": INT,
            "manufacturer": INT,
            "department": TEXT,
            "brand": TEXT,
            "commodity_desc": TEXT,
            "sub_commodity_desc": TEXT,
            "curr_size_of_product": TEXT,
        },
        nullable=(
            "department",
            "commodity_desc",
            "sub_commodity_desc",
            "curr_size_of_product",
        ),
    ),
    "hh_demographic": _schema(
        {
            "classification_1": TEXT,
            "classification_2": TEXT,
            "classification_3": TEXT,
            "homeowner_desc": TEXT,
            "classification_5": TEXT,
            "classification_4": TEXT,
            "kid_category_desc": TEXT,
            "household_key": INT,
        }
    ),
    "campaign_desc": _schema(
        {"description": TEXT, "campaign": INT, "start_day": INT, "end_day": INT}
    ),
    "campaign_table": _schema(
        {"description": TEXT, "household_key": INT, "campaign": INT}
    ),
    "coupon": _schema({"coupon_upc": TEXT, "product_id": INT, "campaign": INT}),
    "coupon_redempt": _schema(
        {"household_key": INT, "day": INT, "coupon_upc": TEXT, "campaign": INT}
    ),
    "transaction_data": _schema(
        {
            "household_key": INT,
            "basket_id": BIGINT,
            "day": INT,
            "product_id": INT,
            "quantity": INT,
            "sales_value": MONEY,
            "store_id": INT,
            "retail_disc": MONEY,
            "trans_time": INT,
            "week_no": INT,
            "coupon_disc": MONEY,
            "coupon_match_disc": MONEY,
        }
    ),
    "causal_data": _schema(
        {
            "product_id": INT,
            "store_id": INT,
            "week_no": INT,
            "display": TEXT,
            "mailer": TEXT,
        }
    ),
}

OUTPUT_SCHEMAS = {
    **SOURCE_SCHEMAS,
    "transaction_data": SOURCE_SCHEMAS["transaction_data"].append(
        pa.field("source_row_id", BIGINT, nullable=False)
    ),
}
