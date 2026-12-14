BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

SET LOCAL TIME ZONE 'UTC';


-- 01. Database identity.

SELECT
    current_database() AS database_name,
    current_user AS database_user;


-- 02. Existing source populations.

SELECT
    (SELECT COUNT(*) FROM public.products)
        AS total_products,
    (SELECT COUNT(*) FROM public.orders)
        AS total_orders,
    (SELECT COUNT(*) FROM public.order_items)
        AS total_order_items,
    (SELECT COUNT(*) FROM public.payments)
        AS total_payments;


-- 03. Product eligibility and price distribution.

SELECT
    COUNT(*) AS total_products,

    COUNT(*) FILTER (
        WHERE is_active
    ) AS active_products,

    COUNT(*) FILTER (
        WHERE NOT is_active
    ) AS inactive_products,

    MIN(unit_price) AS minimum_price,
    MAX(unit_price) AS maximum_price,
    ROUND(AVG(unit_price), 2) AS average_price,

    COUNT(*) FILTER (
        WHERE unit_price < 0
    ) AS negative_prices

FROM public.products;


-- 04. Product and order temporal boundaries.

SELECT
    (
        SELECT MIN(created_at)
        FROM public.products
        WHERE is_active
    ) AS earliest_active_product,

    (
        SELECT MAX(created_at)
        FROM public.products
        WHERE is_active
    ) AS latest_active_product,

    (
        SELECT MIN(order_date)
        FROM public.orders
    ) AS earliest_order,

    (
        SELECT MAX(order_date)
        FROM public.orders
    ) AS latest_order;


-- 05. Temporal product eligibility.

WITH product_bounds AS (
    SELECT
        MIN(created_at) AS earliest_created_at,
        MAX(created_at) AS latest_created_at
    FROM public.products
    WHERE is_active
)

SELECT
    COUNT(*) FILTER (
        WHERE earliest_created_at IS NOT NULL
          AND order_date >= earliest_created_at
    ) AS orders_with_eligible_products,

    COUNT(*) FILTER (
        WHERE earliest_created_at IS NULL
           OR order_date < earliest_created_at
    ) AS orders_without_eligible_products,

    COUNT(*) FILTER (
        WHERE latest_created_at IS NOT NULL
          AND order_date >= latest_created_at
    ) AS orders_after_all_active_products_created

FROM public.orders
CROSS JOIN product_bounds;


-- 06. Existing order statuses.

SELECT
    order_status,
    COUNT(*) AS total_orders
FROM public.orders
GROUP BY order_status
ORDER BY total_orders DESC;


-- 07. Sample eligible products.

SELECT
    product_id,
    sku,
    product_name,
    unit_price,
    is_active,
    created_at

FROM public.products
WHERE is_active
ORDER BY product_id
LIMIT 5;


-- 08. Sample orders.

SELECT
    order_id,
    customer_id,
    order_date,
    order_status,
    updated_at

FROM public.orders
ORDER BY order_id
LIMIT 5;


-- 09. Inspect the order_items schema.

\d+ public.order_items


-- 10. Inspect existing order item indexes.

SELECT
    indexname,
    indexdef

FROM pg_indexes

WHERE schemaname = 'public'
  AND tablename = 'order_items'

ORDER BY indexname;


COMMIT;