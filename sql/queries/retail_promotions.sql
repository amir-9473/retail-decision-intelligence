-- Aggregate at product/store/week before attaching the two promotion flags.
WITH observed AS (
    SELECT product_id, store_id, week_no,
           count(*) AS lines, sum(quantity)::bigint AS sales_quantity,
           sum(sales_value) AS revenue, sum(customer_paid) AS customer_paid,
           sum(regular_shelf_value) AS shelf_value
    FROM retail.transaction_financials
    GROUP BY product_id, store_id, week_no
), classified AS (
    SELECT o.*,
           CASE WHEN p.source_records = 0 THEN 'unknown'
                WHEN p.is_displayed AND p.is_mailed THEN 'display_and_mailer'
                WHEN p.is_displayed THEN 'display_only'
                WHEN p.is_mailed THEN 'mailer_only'
                ELSE 'recorded_neither' END AS promotion_state
    FROM observed AS o
    CROSS JOIN LATERAL (
        SELECT count(*) AS source_records,
               bool_or(c.display <> '0') AS is_displayed, bool_or(c.mailer <> '0') AS is_mailed
        FROM retail.causal_data AS c
        WHERE c.product_id = o.product_id AND c.store_id = o.store_id AND c.week_no = o.week_no
    ) AS p
)
SELECT promotion_state, count(*) AS observed_product_store_weeks,
       sum(lines)::bigint AS lines, sum(sales_quantity)::bigint AS sales_quantity,
       (sum(revenue) * 100)::bigint AS sales_revenue_cents,
       (sum(customer_paid) * 100)::bigint AS customer_paid_cents,
       (sum(shelf_value) * 100)::bigint AS regular_shelf_cents,
       CASE WHEN sum(shelf_value) > 0
            THEN ((sum(shelf_value) - sum(customer_paid)) / sum(shelf_value))::double precision
       END AS discount_rate
FROM classified
GROUP BY promotion_state
ORDER BY promotion_state;
