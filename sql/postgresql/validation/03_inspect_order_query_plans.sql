BEGIN;

SET LOCAL TIME ZONE 'UTC';
SET LOCAL lock_timeout = '5s';


-- 01. Protect the intended development database.

DO $$
BEGIN

    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user'
    THEN
        RAISE EXCEPTION
            'Unsafe database target. Experiment cancelled.';
    END IF;

END;
$$;


-- 02. Refresh planner statistics.

ANALYZE public.orders;


-- ============================================
-- 03. BASELINE: BEFORE EXPERIMENTAL INDEXES
-- ============================================

\echo 'BASELINE INDEX STORAGE'

SELECT
    pg_size_pretty(
        pg_indexes_size('public.orders')
    ) AS indexes_size;


\echo 'BASELINE A: CUSTOMER ORDER HISTORY'

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM public.orders
WHERE customer_id = 'CUST01962'
ORDER BY order_date DESC;


\echo 'BASELINE B: INCREMENTAL EXTRACTION RANGE'

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM public.orders
WHERE updated_at >= TIMESTAMPTZ '2026-11-30 00:00:00+00'
  AND updated_at < TIMESTAMPTZ '2026-12-01 00:00:00+00'
ORDER BY updated_at, order_id;


\echo 'BASELINE C: PENDING ORDERS'

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM public.orders
WHERE order_status = 'PENDING';


\echo 'BASELINE D: DELIVERED ORDERS'

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM public.orders
WHERE order_status = 'DELIVERED';


-- ============================================
-- 04. CREATE EXPERIMENTAL INDEXES
-- ============================================

CREATE INDEX idx_orders_exp_customer_date
ON public.orders (
    customer_id,
    order_date DESC
);


CREATE INDEX idx_orders_exp_updated_id
ON public.orders (
    updated_at,
    order_id
);


CREATE INDEX idx_orders_exp_status
ON public.orders (
    order_status
);


-- ============================================
-- 05. AFTER EXPERIMENTAL INDEXES
-- ============================================

\echo 'AFTER: INDEX STORAGE'

SELECT
    pg_size_pretty(
        pg_indexes_size('public.orders')
    ) AS indexes_size;


SELECT
    index_relation.relname AS index_name,

    pg_size_pretty(
        pg_relation_size(index_relation.oid)
    ) AS index_size

FROM pg_index AS index_info

JOIN pg_class AS index_relation
    ON index_relation.oid = index_info.indexrelid

WHERE index_info.indrelid = 'public.orders'::regclass

ORDER BY index_relation.relname;


\echo 'AFTER A: CUSTOMER ORDER HISTORY'

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM public.orders
WHERE customer_id = 'CUST01962'
ORDER BY order_date DESC;


\echo 'AFTER B: INCREMENTAL EXTRACTION RANGE'

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM public.orders
WHERE updated_at >= TIMESTAMPTZ '2026-11-30 00:00:00+00'
  AND updated_at < TIMESTAMPTZ '2026-12-01 00:00:00+00'
ORDER BY updated_at, order_id;


\echo 'AFTER C: PENDING ORDERS'

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM public.orders
WHERE order_status = 'PENDING';


\echo 'AFTER D: DELIVERED ORDERS'

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM public.orders
WHERE order_status = 'DELIVERED';


-- ============================================
-- 06. ROLLBACK EXPERIMENTAL INDEXES
-- ============================================

ROLLBACK;


-- 07. Verify remaining indexes.

\echo 'FINAL INDEX INVENTORY AFTER ROLLBACK'

SELECT
    indexname,
    indexdef

FROM pg_indexes

WHERE schemaname = 'public'
  AND tablename = 'orders'

ORDER BY indexname;