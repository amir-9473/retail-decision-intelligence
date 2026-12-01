-- KPI parity with the Python basket and period aggregation.
WITH baskets AS (
    SELECT basket_id, household_key, day, week_no, store_id,
           (sum(sales_value) * 100)::bigint AS sales_revenue_cents,
           (sum(customer_paid) * 100)::bigint AS customer_paid_cents,
           (sum(regular_shelf_value) * 100)::bigint AS regular_shelf_cents,
           (-sum(retail_disc + coupon_match_disc) * 100)::bigint AS retailer_discount_cents,
           (-sum(coupon_disc) * 100)::bigint AS coupon_discount_cents,
           sum(quantity)::bigint AS sales_quantity,
           count(*) AS lines
    FROM retail.transaction_financials
    GROUP BY basket_id, household_key, day, week_no, store_id
), periods AS MATERIALIZED (
    SELECT b.*, scope.grain, scope.period, scope.expected_days
    FROM baskets AS b
    CROSS JOIN LATERAL (
        VALUES ('all', 0, NULL::integer), ('day', b.day, 1), ('week', b.week_no, 7),
               ('period_28d', (b.day - 1) / 28 + 1, 28)
    ) AS scope(grain, period, expected_days)
), sales AS (
    SELECT grain, period, min(day) AS first_day, max(day) AS last_day,
           count(DISTINCT day) AS days_observed,
           expected_days IS NULL OR (
               count(DISTINCT day) = expected_days AND max(day) - min(day) + 1 = expected_days
           ) AS complete,
           sum(sales_revenue_cents)::bigint AS sales_revenue_cents,
           sum(customer_paid_cents)::bigint AS customer_paid_cents,
           sum(regular_shelf_cents)::bigint AS regular_shelf_cents,
           sum(retailer_discount_cents)::bigint AS retailer_discount_cents,
           sum(coupon_discount_cents)::bigint AS coupon_discount_cents,
           sum(sales_quantity)::bigint AS sales_quantity,
           sum(lines)::bigint AS lines, count(*) AS baskets
    FROM periods
    GROUP BY grain, period, expected_days
), household_periods AS (
    SELECT grain, period, household_key, count(*) AS household_baskets
    FROM periods
    GROUP BY grain, period, household_key
), households AS (
    SELECT grain, period, count(*) AS active_households,
           count(*) FILTER (WHERE household_baskets >= 2) AS repeat_households
    FROM household_periods
    GROUP BY grain, period
), paired AS (
    SELECT sales.*, h.active_households, h.repeat_households,
           lag(period) OVER period_order AS previous_period,
           lag(last_day) OVER period_order AS previous_last_day,
           lag(complete) OVER period_order AS previous_complete,
           lag(sales_revenue_cents) OVER period_order AS previous_revenue
    FROM sales
    JOIN households AS h USING (grain, period)
    WINDOW period_order AS (PARTITION BY grain ORDER BY period)
)
SELECT grain, period, first_day, last_day, days_observed, complete,
       sales_revenue_cents, customer_paid_cents, regular_shelf_cents,
       retailer_discount_cents, coupon_discount_cents, sales_quantity, lines, baskets,
       active_households, repeat_households,
       sales_revenue_cents::double precision / baskets AS average_order_value_cents,
       lines::double precision / baskets AS average_basket_size,
       sales_quantity::double precision / baskets AS average_raw_quantity_per_basket,
       repeat_households::double precision / active_households AS repeat_purchase_rate,
       CASE WHEN regular_shelf_cents > 0 THEN
           (regular_shelf_cents - customer_paid_cents)::double precision / regular_shelf_cents
       END AS discount_rate,
       baskets::double precision / active_households AS purchase_frequency,
       CASE WHEN complete AND previous_complete AND period = previous_period + 1
                     AND first_day = previous_last_day + 1 AND previous_revenue > 0
            THEN sales_revenue_cents::double precision / previous_revenue - 1
       END AS sales_growth
FROM paired
ORDER BY grain, period;
