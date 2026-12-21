BEGIN TRANSACTION READ ONLY;

SET LOCAL TIME ZONE 'UTC';


-- 01. Verify database identity.

SELECT
    current_database() AS database_name,
    current_user AS database_user,
    current_setting('TimeZone') AS timezone,
    current_setting('transaction_read_only') AS read_only;


-- 02. Verify source populations.

SELECT
    'orders' AS table_name,
    COUNT(*) AS row_count
FROM public.orders

UNION ALL

SELECT
    'order_items',
    COUNT(*)
FROM public.order_items

UNION ALL

SELECT
    'payments',
    COUNT(*)
FROM public.payments;


-- 03. Profile the payment table columns.

SELECT
    ordinal_position,
    column_name,
    data_type,
    is_nullable,
    numeric_precision,
    numeric_scale,
    column_default
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'payments'
ORDER BY ordinal_position;


-- 04. Inspect payment constraints.

SELECT
    conname AS constraint_name,
    contype AS constraint_type,
    pg_get_constraintdef(oid) AS definition
FROM pg_constraint
WHERE conrelid = 'public.payments'::regclass
ORDER BY conname;


-- 05. Inspect payment indexes.

SELECT
    indexname,
    indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename = 'payments'
ORDER BY indexname;


-- 06. Profile order statuses and timestamps.

SELECT
    order_status,
    COUNT(*) AS order_count,
    MIN(order_date) AS earliest_order,
    MAX(order_date) AS latest_order,
    MAX(updated_at) AS latest_update
FROM public.orders
GROUP BY order_status
ORDER BY order_count DESC;


-- 07. Verify order item coverage.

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
    COUNT(*) AS total_orders,
    COUNT(ot.order_id) AS orders_with_items,
    COUNT(*) FILTER (
        WHERE ot.order_id IS NULL
    ) AS orders_without_items,
    COUNT(*) FILTER (
        WHERE ot.order_value <= 0
    ) AS nonpositive_order_values,
    MIN(ot.order_value) AS minimum_order_value,
    MAX(ot.order_value) AS maximum_order_value,
    ROUND(AVG(ot.order_value), 2) AS average_order_value,
    SUM(ot.order_value) AS total_merchandise_value
FROM public.orders AS o
LEFT JOIN order_totals AS ot
    ON o.order_id = ot.order_id;


-- 08. Calculate merchandise value by order status.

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
    COUNT(*) AS order_count,
    SUM(ot.item_count) AS total_items,
    SUM(ot.total_units) AS total_units,
    SUM(ot.order_value) AS total_merchandise_value,
    ROUND(AVG(ot.order_value), 2) AS average_order_value
FROM public.orders AS o
JOIN order_totals AS ot
    ON o.order_id = ot.order_id
GROUP BY o.order_status
ORDER BY order_count DESC;


-- 09. Verify order chronology.

SELECT
    COUNT(*) FILTER (
        WHERE updated_at < order_date
    ) AS updates_before_order_creation,

    COUNT(*) FILTER (
        WHERE order_date >=
            TIMESTAMPTZ '2026-12-01 00:00:00+00'
    ) AS orders_at_or_after_cutoff,

    COUNT(*) FILTER (
        WHERE updated_at >=
            TIMESTAMPTZ '2026-12-01 00:00:00+00'
    ) AS updates_at_or_after_cutoff
FROM public.orders;


-- 10. Inspect elapsed time between creation and update.

SELECT
    order_status,
    ROUND(
        MIN(
            EXTRACT(EPOCH FROM (updated_at - order_date))
        ) / 3600,
        2
    ) AS minimum_elapsed_hours,

    ROUND(
        AVG(
            EXTRACT(EPOCH FROM (updated_at - order_date))
        ) / 3600,
        2
    ) AS average_elapsed_hours,

    ROUND(
        MAX(
            EXTRACT(EPOCH FROM (updated_at - order_date))
        ) / 3600,
        2
    ) AS maximum_elapsed_hours
FROM public.orders
GROUP BY order_status
ORDER BY order_status;


-- 11. Inspect the first ten payment reference candidates.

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
    o.order_id,
    o.customer_id,
    o.order_status,
    o.order_date,
    o.updated_at,
    ot.item_count,
    ot.total_units,
    ot.order_value
FROM public.orders AS o
JOIN order_totals AS ot
    ON o.order_id = ot.order_id
ORDER BY o.order_id
LIMIT 10;


COMMIT;