BEGIN TRANSACTION READ ONLY;

SET LOCAL TIME ZONE 'UTC';


-- 01. Database identity.

SELECT
    current_database() AS database_name,
    current_user AS database_user;


-- 02. Dataset population.

SELECT
    (SELECT COUNT(*) FROM public.products)
        AS total_products,

    (SELECT COUNT(*) FROM public.orders)
        AS total_orders,

    (SELECT COUNT(*) FROM public.order_items)
        AS total_order_items,

    (SELECT COUNT(*) FROM public.payments)
        AS total_payments;


-- 03. Order completeness and uniqueness.

SELECT
    COUNT(*) AS total_orders,
    COUNT(DISTINCT order_id) AS unique_orders,

    COUNT(*) - COUNT(DISTINCT order_id)
        AS duplicate_order_ids,

    COUNT(DISTINCT customer_id)
        AS purchasing_customers,

    MIN(order_id) AS first_order_id,
    MAX(order_id) AS last_order_id

FROM public.orders;


-- 04. Invalid identifiers and required fields.

SELECT
    COUNT(*) FILTER (
        WHERE order_id !~ '^ORD[0-9]{6}$'
           OR order_id = 'ORD000000'
    ) AS invalid_order_ids,

    COUNT(*) FILTER (
        WHERE customer_id !~ '^CUST[0-9]{5,16}$'
    ) AS invalid_customer_ids,

    COUNT(*) FILTER (
        WHERE order_id IS NULL
           OR customer_id IS NULL
           OR order_date IS NULL
           OR order_status IS NULL
           OR updated_at IS NULL
    ) AS incomplete_orders

FROM public.orders;


-- 05. Temporal consistency.

SELECT
    MIN(order_date) AS earliest_order,
    MAX(order_date) AS latest_order,
    MAX(updated_at) AS latest_update,

    COUNT(*) FILTER (
        WHERE updated_at < order_date
    ) AS invalid_update_chronology,

    COUNT(*) FILTER (
        WHERE order_date < TIMESTAMPTZ '2026-01-01 00:00:00+00'
           OR order_date >= TIMESTAMPTZ '2026-12-01 00:00:00+00'
    ) AS orders_outside_period,

    COUNT(*) FILTER (
        WHERE updated_at >= TIMESTAMPTZ '2026-12-01 00:00:00+00'
    ) AS invalid_update_cutoff

FROM public.orders;


-- 06. Order status distribution.

SELECT
    order_status,
    COUNT(*) AS total_orders,

    ROUND(
        COUNT(*) * 100.0
        / SUM(COUNT(*)) OVER (),
        3
    ) AS percentage

FROM public.orders
GROUP BY order_status
ORDER BY total_orders DESC;


-- 07. Monthly order distribution.

SELECT
    TO_CHAR(
        order_date AT TIME ZONE 'UTC',
        'YYYY-MM'
    ) AS order_month,

    COUNT(*) AS total_orders

FROM public.orders
GROUP BY order_month
ORDER BY order_month;


-- 08. Customer purchasing behaviour.

WITH customer_orders AS (

    SELECT
        customer_id,
        COUNT(*) AS order_count

    FROM public.orders
    GROUP BY customer_id

)

SELECT
    COUNT(*) AS purchasing_customers,
    MIN(order_count) AS minimum_orders,
    MAX(order_count) AS maximum_orders,
    ROUND(AVG(order_count), 2) AS average_orders

FROM customer_orders;


-- 09. Top ten purchasing customers.

SELECT
    customer_id,
    COUNT(*) AS total_orders

FROM public.orders
GROUP BY customer_id
ORDER BY total_orders DESC, customer_id
LIMIT 10;


-- 10. Sample stored records.

SELECT
    order_id,
    customer_id,
    order_date,
    order_status,
    updated_at

FROM public.orders
ORDER BY order_id
LIMIT 5;


COMMIT;