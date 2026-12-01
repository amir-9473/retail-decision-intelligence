-- Check additive totals by product, department/category, and store in one scan.
SELECT CASE WHEN GROUPING(t.product_id) = 0 THEN 'products'
            WHEN GROUPING(t.store_id) = 0 THEN 'stores' ELSE 'categories' END AS grain,
       t.product_id, t.store_id, p.department, p.commodity_desc,
       (sum(t.sales_value) * 100)::bigint AS sales_revenue_cents,
       sum(t.quantity)::bigint AS sales_quantity, count(*) AS lines
FROM retail.transaction_data AS t
JOIN retail.product AS p USING (product_id)
GROUP BY GROUPING SETS ((t.product_id), (t.store_id), (p.department, p.commodity_desc));
