-- OmniCommerce initial development snapshot, seed 42.
-- Run after loading payments. All amounts are in RM.
-- The last result is a checklist. Every row should say PASS.
-- SQL execution success alone does not establish that the controls match.

BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY;
SET LOCAL TIME ZONE 'UTC';

-- 1. Confirm the connection and the grain of each table.
SELECT current_database() AS database_name, current_user AS database_user,
       (SELECT COUNT(*) FROM public.products) AS products,
       (SELECT COUNT(*) FROM public.orders) AS orders,
       (SELECT COUNT(*) FROM public.order_items) AS item_lines,
       (SELECT COUNT(*) FROM public.payments) AS attempts;

-- 2. Each payment row stores the latest state of ONE attempt.
-- An order can appear under both FAILED and PAID. Do not add the order counts.
SELECT payment_status, COUNT(*) AS attempts,
       COUNT(DISTINCT order_id) AS orders_in_status,
       SUM(amount) AS attempted_rm,
       SUM(CASE WHEN payment_status = 'PAID' THEN amount ELSE 0.00 END) AS net_paid_rm
FROM public.payments
GROUP BY payment_status
ORDER BY attempts DESC;

SELECT payment_method, COUNT(*) AS attempts
FROM public.payments
GROUP BY payment_method
ORDER BY payment_method;

-- 3. Trace one ordinary purchase and one retry. Group the basket before joining.
-- ORD000007 has two attempts at RM 6.14, but only one contributes to net paid.
WITH baskets AS (
    SELECT order_id, SUM(quantity * unit_price) AS basket_rm
    FROM public.order_items
    WHERE order_id IN ('ORD000001', 'ORD000007')
    GROUP BY order_id
)
SELECT o.order_id, b.basket_rm, p.payment_id, p.payment_method, p.payment_status,
       p.amount AS attempted_rm,
       CASE WHEN p.payment_status = 'PAID' THEN p.amount ELSE 0.00 END AS net_paid_rm,
       p.created_at, p.updated_at
FROM public.orders AS o
LEFT JOIN baskets AS b ON b.order_id = o.order_id
LEFT JOIN public.payments AS p ON p.order_id = o.order_id
WHERE o.order_id IN ('ORD000001', 'ORD000007')
ORDER BY o.order_id, p.payment_id;

-- 4. Independent controls. Calculate money from payment rows and basket amounts
-- from item rows separately. Both aggregates have one row per order at the join.
WITH baskets AS (
    SELECT order_id, COUNT(*) AS lines, SUM(quantity) AS units,
           SUM(quantity * unit_price) AS basket_rm
    FROM public.order_items
    GROUP BY order_id
),
attempts AS (
    SELECT order_id, COUNT(*) AS n,
           MIN(amount) AS smallest_rm, MAX(amount) AS largest_rm,
           COUNT(*) FILTER (WHERE payment_status = 'PAID') AS paid_count,
           SUM(CASE WHEN payment_status = 'PAID' THEN amount ELSE 0.00 END) AS paid_rm,
           MAX(payment_status) FILTER (WHERE RIGHT(payment_id, 2) = '01') AS first_state,
           MAX(payment_status) FILTER (WHERE RIGHT(payment_id, 2) = '02') AS retry_state,
           MAX(created_at) FILTER (WHERE RIGHT(payment_id, 2) = '01') AS first_start,
           MAX(updated_at) FILTER (WHERE RIGHT(payment_id, 2) = '01') AS first_end,
           MAX(created_at) FILTER (WHERE RIGHT(payment_id, 2) = '02') AS retry_start,
           MAX(updated_at) FILTER (WHERE RIGHT(payment_id, 2) = '02') AS retry_end
    FROM public.payments
    GROUP BY order_id
),
per_order AS (
    SELECT o.order_id, o.order_status, b.basket_rm, a.n, a.paid_count,
           a.smallest_rm, a.largest_rm, a.paid_rm,
           CASE
               WHEN o.order_status IN ('CONFIRMED', 'SHIPPED', 'DELIVERED')
                   THEN b.basket_rm
               ELSE 0.00
           END AS expected_paid_rm,
           CASE
               WHEN o.order_status = 'PENDING' THEN
                   a.n = 1 AND a.first_state = 'PENDING' AND a.first_end = o.order_date
               WHEN o.order_status = 'CANCELLED' THEN
                   a.n = 1 AND (a.first_state = 'FAILED' OR
                       (a.first_state = 'REFUNDED' AND a.first_end = o.updated_at
                        AND a.first_end > o.order_date))
               WHEN o.order_status IN ('CONFIRMED', 'SHIPPED', 'DELIVERED') THEN
                   (a.n = 1 AND a.first_state = 'PAID') OR
                   (a.n = 2 AND a.first_state = 'FAILED' AND a.retry_state = 'PAID'
                    AND a.first_end >= a.first_start + INTERVAL '1 second'
                    AND a.retry_start >= a.first_end + INTERVAL '1 second'
                    AND a.retry_end >= a.retry_start + INTERVAL '1 second')
               ELSE FALSE
           END AS valid_sequence
    FROM public.orders AS o
    LEFT JOIN baskets AS b ON b.order_id = o.order_id
    LEFT JOIN attempts AS a ON a.order_id = o.order_id
),
order_checks AS (
    SELECT COUNT(*) AS parent_orders,
           COUNT(*) FILTER (WHERE basket_rm IS NULL) AS missing_baskets,
           COUNT(*) FILTER (WHERE n IS NULL) AS missing_payments,
           COUNT(*) FILTER (WHERE n = 2) AS retry_orders,
           COUNT(*) FILTER (WHERE paid_count > 1) AS double_paid,
           COUNT(*) FILTER (WHERE n IS NOT NULL AND valid_sequence IS NOT TRUE)
               AS bad_sequences,
           COUNT(*) FILTER (WHERE n IS NOT NULL AND
               (smallest_rm IS DISTINCT FROM basket_rm OR largest_rm IS DISTINCT FROM basket_rm))
               AS wrong_basket_amounts,
           COUNT(*) FILTER (WHERE paid_rm IS DISTINCT FROM expected_paid_rm) AS wrong_net_orders,
           SUM(expected_paid_rm) AS net_from_orders
    FROM per_order
),
payment_checks AS (
    SELECT COUNT(*) AS attempts, COUNT(DISTINCT p.payment_id) AS unique_ids,
           COUNT(DISTINCT p.order_id) AS covered_orders,
           COUNT(*) FILTER (WHERE o.order_id IS NULL) AS orphans,
           COUNT(*) FILTER (WHERE p.payment_id !~ '^PAY[0-9]{6}0[12]$'
               OR p.order_id <> 'ORD' || SUBSTR(p.payment_id, 4, 6)) AS bad_ids,
           COUNT(*) FILTER (WHERE p.created_at < o.order_date OR p.updated_at < p.created_at
               OR p.updated_at > o.updated_at
               OR (RIGHT(p.payment_id, 2) = '01' AND p.created_at <> o.order_date)) AS bad_times,
           COUNT(*) FILTER (WHERE p.payment_status = 'PAID') AS paid,
           COUNT(*) FILTER (WHERE p.payment_status = 'FAILED') AS failed,
           COUNT(*) FILTER (WHERE p.payment_status = 'REFUNDED') AS refunded,
           COUNT(*) FILTER (WHERE p.payment_status = 'PENDING') AS pending,
           SUM(p.amount) AS attempted_rm,
           SUM(p.amount) FILTER (WHERE p.payment_status IN ('PAID', 'REFUNDED')) AS gross_rm,
           SUM(p.amount) FILTER (WHERE p.payment_status = 'REFUNDED') AS refunds_rm,
           SUM(p.amount) FILTER (WHERE p.payment_status = 'PAID') AS net_rm
    FROM public.payments AS p
    LEFT JOIN public.orders AS o ON o.order_id = p.order_id
),
item_checks AS (
    SELECT SUM(lines) AS item_lines, SUM(units) AS units, SUM(basket_rm) AS merchandise_rm
    FROM baskets
)
SELECT c.control, c.expected, c.actual,
       CASE WHEN c.actual = c.expected THEN 'PASS' ELSE 'FAIL' END AS result
FROM order_checks AS o
CROSS JOIN payment_checks AS p
CROSS JOIN item_checks AS i
CROSS JOIN LATERAL (VALUES
    ( 1, 'Parent orders',             100000, o.parent_orders),
    ( 2, 'Item lines',                245070, i.item_lines),
    ( 3, 'Units',                     347701, i.units),
    ( 4, 'Merchandise RM',       43510455.90, i.merchandise_rm),
    ( 5, 'Payment attempts',          104757, p.attempts),
    ( 6, 'Unique payment IDs',        104757, p.unique_ids),
    ( 7, 'Covered orders',            100000, p.covered_orders),
    ( 8, 'Orders with retry',           4757, o.retry_orders),
    ( 9, 'Paid attempts',              94364, p.paid),
    (10, 'Failed attempts',             7793, p.failed),
    (11, 'Refunded attempts',           2053, p.refunded),
    (12, 'Pending attempts',             547, p.pending),
    (13, 'Attempted RM',         45551780.48, p.attempted_rm),
    (14, 'Gross captured RM',    41932744.29, p.gross_rm),
    (15, 'Full refunds RM',        900931.25, p.refunds_rm),
    (16, 'Net paid RM',          41031813.04, p.net_rm),
    (17, 'Net from orders RM',   41031813.04, o.net_from_orders),
    (18, 'Gross minus refunds minus net RM', 0.00, p.gross_rm - p.refunds_rm - p.net_rm),
    (19, 'Orders without baskets',         0, o.missing_baskets),
    (20, 'Orders without payments',        0, o.missing_payments),
    (21, 'Orphan attempts',               0, p.orphans),
    (22, 'Invalid payment IDs',           0, p.bad_ids),
    (23, 'Invalid attempt times',         0, p.bad_times),
    (24, 'Invalid attempt sequences',     0, o.bad_sequences),
    (25, 'Orders paid twice',             0, o.double_paid),
    (26, 'Orders with wrong amounts',     0, o.wrong_basket_amounts),
    (27, 'Orders with wrong net paid',    0, o.wrong_net_orders)
) AS c(position_no, control, expected, actual)
ORDER BY c.position_no;

COMMIT;
