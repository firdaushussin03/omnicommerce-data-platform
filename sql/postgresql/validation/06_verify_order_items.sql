BEGIN TRANSACTION
    ISOLATION LEVEL REPEATABLE READ
    READ ONLY;

SET LOCAL TIME ZONE 'UTC';


-- 01. Database identity.

SELECT
    current_database() AS database_name,
    current_user AS database_user;


-- 02. Complete e-commerce population.

SELECT
    (SELECT COUNT(*) FROM public.products) AS products,
    (SELECT COUNT(*) FROM public.orders) AS orders,
    (SELECT COUNT(*) FROM public.order_items) AS order_items,
    (SELECT COUNT(*) FROM public.payments) AS payments;


-- 03. Order item population and financial totals.

SELECT
    COUNT(*) AS total_items,

    COUNT(DISTINCT order_item_id)
        AS unique_item_ids,

    COUNT(DISTINCT order_id)
        AS covered_orders,

    COUNT(DISTINCT product_id)
        AS purchased_products,

    SUM(quantity) AS total_units,

    SUM(quantity * unit_price)
        AS total_order_value,

    MIN(order_item_id) AS first_item_id,
    MAX(order_item_id) AS last_item_id

FROM public.order_items;


-- 04. Record-level integrity.

SELECT
    COUNT(*) FILTER (
        WHERE i.order_item_id !~ '^OIT[0-9]{6}$'
           OR i.order_item_id = 'OIT000000'
    ) AS invalid_item_ids,

    COUNT(*) FILTER (
        WHERE i.quantity NOT BETWEEN 1 AND 4
    ) AS invalid_quantities,

    COUNT(*) FILTER (
        WHERE i.unit_price < 0
           OR i.unit_price = 'NaN'::numeric
    ) AS invalid_prices,

    COUNT(*) FILTER (
        WHERE o.order_id IS NULL
    ) AS orphan_order_references,

    COUNT(*) FILTER (
        WHERE p.product_id IS NULL
    ) AS orphan_product_references,

    COUNT(*) FILTER (
        WHERE p.is_active = FALSE
    ) AS inactive_product_purchases,

    COUNT(*) FILTER (
        WHERE p.created_at > o.order_date
    ) AS purchases_before_product_creation,

    COUNT(*) FILTER (
        WHERE i.unit_price IS DISTINCT FROM p.unit_price
    ) AS initial_catalog_price_mismatches

FROM public.order_items AS i

LEFT JOIN public.orders AS o
    ON i.order_id = o.order_id

LEFT JOIN public.products AS p
    ON i.product_id = p.product_id;


-- 05. Duplicate product lines within orders.

SELECT
    COUNT(*) AS duplicate_order_product_pairs,

    COALESCE(
        SUM(duplicate_count - 1),
        0
    ) AS excess_item_records

FROM (
    SELECT
        order_id,
        product_id,
        COUNT(*) AS duplicate_count

    FROM public.order_items

    GROUP BY
        order_id,
        product_id

    HAVING COUNT(*) > 1
) AS duplicate_pairs;


-- 06. Verify item coverage for every parent order.

WITH item_counts AS (
    SELECT
        order_id,
        COUNT(*) AS item_count

    FROM public.order_items
    GROUP BY order_id
)

SELECT
    COUNT(*) AS total_orders,

    COUNT(*) FILTER (
        WHERE i.order_id IS NULL
    ) AS orders_without_items,

    COUNT(*) FILTER (
        WHERE i.item_count > 5
    ) AS orders_with_excess_items,

    MIN(COALESCE(i.item_count, 0))
        AS minimum_items_per_order,

    MAX(COALESCE(i.item_count, 0))
        AS maximum_items_per_order,

    ROUND(
        AVG(COALESCE(i.item_count, 0)),
        4
    ) AS average_items_per_order

FROM public.orders AS o

LEFT JOIN item_counts AS i
    ON o.order_id = i.order_id;


-- 07. Item count distribution.

WITH item_counts AS (
    SELECT
        order_id,
        COUNT(*) AS item_count

    FROM public.order_items
    GROUP BY order_id
)

SELECT
    item_count,
    COUNT(*) AS total_orders

FROM item_counts
GROUP BY item_count
ORDER BY item_count;


-- 08. Quantity distribution.

SELECT
    quantity,
    COUNT(*) AS item_lines,
    SUM(quantity) AS total_units

FROM public.order_items
GROUP BY quantity
ORDER BY quantity;


-- 09. Order-level monetary profile.

WITH order_totals AS (
    SELECT
        order_id,
        SUM(quantity * unit_price) AS order_value

    FROM public.order_items
    GROUP BY order_id
)

SELECT
    COUNT(*) AS total_orders,

    SUM(order_value) AS total_order_value,

    ROUND(AVG(order_value), 2)
        AS average_order_value,

    MIN(order_value) AS minimum_order_value,

    MAX(order_value) AS maximum_order_value

FROM order_totals;


-- 10. Transaction value by order status.

WITH order_totals AS (
    SELECT
        order_id,
        COUNT(*) AS item_count,
        SUM(quantity) AS total_units,
        SUM(quantity * unit_price) AS order_value

    FROM public.order_items
    GROUP BY order_id
)

SELECT
    o.order_status,

    COUNT(*) AS total_orders,

    SUM(COALESCE(t.item_count, 0))
        AS item_lines,

    SUM(COALESCE(t.total_units, 0))
        AS total_units,

    SUM(COALESCE(t.order_value, 0))
        AS total_order_value,

    ROUND(
        AVG(COALESCE(t.order_value, 0)),
        2
    ) AS average_order_value

FROM public.orders AS o

LEFT JOIN order_totals AS t
    ON o.order_id = t.order_id

GROUP BY o.order_status

ORDER BY total_orders DESC;


-- 11. Top ten products by item lines.

SELECT
    i.product_id,
    p.product_name,

    COUNT(*) AS item_lines,

    SUM(i.quantity) AS total_units,

    SUM(i.quantity * i.unit_price)
        AS total_order_value

FROM public.order_items AS i

JOIN public.products AS p
    ON i.product_id = p.product_id

GROUP BY
    i.product_id,
    p.product_name

ORDER BY
    item_lines DESC,
    i.product_id

LIMIT 10;


-- 12. First order item breakdown.

SELECT
    i.order_item_id,
    i.order_id,
    i.product_id,
    p.product_name,
    i.quantity,
    i.unit_price,

    i.quantity * i.unit_price
        AS line_total

FROM public.order_items AS i

JOIN public.products AS p
    ON i.product_id = p.product_id

WHERE i.order_id = 'ORD000001'

ORDER BY i.order_item_id;


-- 13. First order financial reconciliation.

SELECT
    order_id,
    COUNT(*) AS item_lines,
    SUM(quantity) AS total_units,
    SUM(quantity * unit_price) AS order_value

FROM public.order_items

WHERE order_id = 'ORD000001'

GROUP BY order_id;


-- 14. Existing index inventory.

SELECT
    indexname,
    indexdef

FROM pg_indexes

WHERE schemaname = 'public'
  AND tablename = 'order_items'

ORDER BY indexname;


-- 15. Table and index storage.

SELECT
    pg_size_pretty(
        pg_relation_size('public.order_items')
    ) AS main_table_size,

    pg_size_pretty(
        pg_indexes_size('public.order_items')
    ) AS indexes_size,

    pg_size_pretty(
        pg_total_relation_size('public.order_items')
    ) AS total_relation_size;


-- 16. Estimated table statistics.

SELECT
    relname,
    n_live_tup,
    n_dead_tup,
    last_analyze,
    last_autoanalyze

FROM pg_stat_user_tables

WHERE schemaname = 'public'
  AND relname = 'order_items';


COMMIT;