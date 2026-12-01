CREATE SCHEMA IF NOT EXISTS retail;

CREATE TABLE IF NOT EXISTS retail.product (
    product_id integer PRIMARY KEY,
    manufacturer integer NOT NULL,
    department text,
    brand text NOT NULL,
    commodity_desc text,
    sub_commodity_desc text,
    curr_size_of_product text
);

CREATE TABLE IF NOT EXISTS retail.hh_demographic (
    classification_1 text NOT NULL,
    classification_2 text NOT NULL,
    classification_3 text NOT NULL,
    homeowner_desc text NOT NULL,
    classification_5 text NOT NULL,
    classification_4 text NOT NULL,
    kid_category_desc text NOT NULL,
    household_key integer PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS retail.campaign_desc (
    description text NOT NULL,
    campaign integer PRIMARY KEY,
    start_day integer NOT NULL CHECK (start_day > 0),
    end_day integer NOT NULL CHECK (end_day >= start_day)
);

CREATE TABLE IF NOT EXISTS retail.campaign_table (
    description text NOT NULL,
    household_key integer NOT NULL,
    campaign integer NOT NULL REFERENCES retail.campaign_desc,
    PRIMARY KEY (household_key, campaign)
);

CREATE TABLE IF NOT EXISTS retail.coupon (
    coupon_upc text NOT NULL,
    product_id integer NOT NULL REFERENCES retail.product,
    campaign integer NOT NULL REFERENCES retail.campaign_desc,
    PRIMARY KEY (campaign, coupon_upc, product_id)
);

CREATE TABLE IF NOT EXISTS retail.coupon_redempt (
    household_key integer NOT NULL,
    day integer NOT NULL CHECK (day > 0),
    coupon_upc text NOT NULL,
    campaign integer NOT NULL,
    PRIMARY KEY (household_key, campaign, coupon_upc, day),
    FOREIGN KEY (household_key, campaign) REFERENCES retail.campaign_table
);

CREATE TABLE IF NOT EXISTS retail.transaction_data (
    household_key integer NOT NULL,
    basket_id bigint NOT NULL,
    day integer NOT NULL CHECK (day > 0),
    product_id integer NOT NULL REFERENCES retail.product,
    quantity integer NOT NULL,
    sales_value numeric(12, 2) NOT NULL,
    store_id integer NOT NULL,
    retail_disc numeric(12, 2) NOT NULL,
    trans_time integer NOT NULL CHECK (trans_time BETWEEN 0 AND 2359 AND mod(trans_time, 100) < 60),
    week_no integer NOT NULL CHECK (week_no > 0),
    coupon_disc numeric(12, 2) NOT NULL,
    coupon_match_disc numeric(12, 2) NOT NULL,
    source_row_id bigint PRIMARY KEY CHECK (source_row_id > 0)
);

CREATE TABLE IF NOT EXISTS retail.causal_data (
    product_id integer NOT NULL REFERENCES retail.product,
    store_id integer NOT NULL,
    week_no integer NOT NULL CHECK (week_no > 0),
    display text NOT NULL,
    mailer text NOT NULL,
    PRIMARY KEY (product_id, store_id, week_no, display, mailer)
);

CREATE TABLE IF NOT EXISTS retail.dataset_load (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    snapshot_id text NOT NULL,
    audit jsonb NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS transaction_product_week_idx
    ON retail.transaction_data (product_id, week_no);
CREATE INDEX IF NOT EXISTS transaction_household_day_idx
    ON retail.transaction_data (household_key, day);
CREATE INDEX IF NOT EXISTS transaction_basket_idx
    ON retail.transaction_data (basket_id);

CREATE OR REPLACE VIEW retail.promotion_week AS
SELECT product_id, store_id, week_no, count(*) AS source_records,
       bool_or(display <> '0') AS is_displayed,
       bool_or(mailer <> '0') AS is_mailed
FROM retail.causal_data
GROUP BY product_id, store_id, week_no;

CREATE OR REPLACE VIEW retail.transaction_financials AS
SELECT
    t.*,
    t.sales_value + t.coupon_disc AS customer_paid,
    t.sales_value - t.retail_disc - t.coupon_match_disc AS regular_shelf_value,
    CASE WHEN t.quantity > 0 THEN (t.sales_value + t.coupon_disc) / t.quantity END
        AS customer_paid_per_unit,
    CASE WHEN t.quantity > 0 THEN t.sales_value / t.quantity END AS retailer_sales_per_unit,
    CASE WHEN t.quantity > 0
        THEN (t.sales_value - t.retail_disc - t.coupon_match_disc) / t.quantity END
        AS regular_shelf_price_per_unit,
    t.quantity < 0 OR t.sales_value < 0 AS has_negative_quantity_or_sales
FROM retail.transaction_data AS t;
