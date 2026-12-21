-- Post-migration inspection on development. This file can be repeated.
-- Use 10_compare_payment_indexes.sql only on the original PK-only baseline.
-- The three SELECTs below are identical to the benchmark workloads.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL statement_timeout = '60s';

DO $guard$
BEGIN
    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user' THEN
        RAISE EXCEPTION 'Expected the development e-commerce database and role.';
    END IF;
END;
$guard$;

-- 01. Inspect the persistent definitions, readiness and actual storage.
SELECT current_database() AS database_name, current_user AS database_user,
       current_setting('block_size') AS block_bytes,
       current_setting('work_mem') AS work_mem;

SELECT c.relname AS index_name, i.indisvalid AS valid, i.indisready AS ready,
       i.indisunique AS is_unique,
       pg_size_pretty(pg_relation_size(i.indexrelid)) AS index_size,
       pg_get_indexdef(i.indexrelid) AS definition
FROM pg_index AS i
JOIN pg_class AS c ON c.oid = i.indexrelid
WHERE i.indrelid = 'public.payments'::regclass
ORDER BY c.relname;

SELECT pg_size_pretty(pg_relation_size('public.payments')) AS main_table,
       pg_size_pretty(pg_indexes_size('public.payments')) AS all_indexes,
       pg_size_pretty(pg_total_relation_size('public.payments')) AS total_relation;

-- 02. Check that all three indexes exist and the seed controls still match.
DO $controls$
BEGIN
    IF (SELECT COUNT(*) FROM pg_index AS i
        JOIN pg_class AS c ON c.oid = i.indexrelid
        WHERE i.indrelid = 'public.payments'::regclass
          AND i.indisvalid AND i.indisready AND i.indislive
          AND c.relname IN ('payments_pkey', 'idx_payments_order',
                            'idx_payments_pending_created')) <> 3 THEN
        RAISE EXCEPTION 'Expected three valid payment indexes.';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.payments
        HAVING COUNT(*) = 104757
           AND COUNT(DISTINCT order_id) = 100000
           AND COUNT(*) FILTER (WHERE order_id = 'ORD000007') = 2
           AND COUNT(*) FILTER (WHERE payment_status = 'PENDING') = 547
           AND SUM(amount) FILTER (WHERE payment_status = 'PAID') = 41031813.04
    ) THEN
        RAISE EXCEPTION 'Unexpected seed controls. Run payment reconciliation.';
    END IF;
END;
$controls$;

-- 03. Inspect the plans chosen by the optimizer without forcing an index.
-- These are single measurements. Use the earlier five-run medians for timing.

-- A. Payment history for the retry order. Expect 2 output rows.
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
    SELECT payment_id, order_id, amount, payment_method,
           payment_status, created_at, updated_at
    FROM public.payments
    WHERE order_id = 'ORD000007'
    ORDER BY payment_id;

-- B. Oldest pending payments. Expect 50 output rows.
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
    SELECT payment_id, order_id, amount, created_at
    FROM public.payments
    WHERE payment_status = 'PENDING'
    ORDER BY created_at, payment_id
    LIMIT 50;

-- C. Reconciliation by order. Expect 100,000 output rows.
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
    SELECT
        order_id,
        COUNT(*) AS attempt_count,
        COUNT(*) FILTER (WHERE payment_status = 'PAID') AS paid_count,
        SUM(amount) AS attempted_value,
        SUM(CASE WHEN payment_status IN ('PAID', 'REFUNDED')
                 THEN amount ELSE 0.00 END) AS gross_captured,
        SUM(CASE WHEN payment_status = 'REFUNDED'
                 THEN amount ELSE 0.00 END) AS refunded_value,
        SUM(CASE WHEN payment_status = 'PAID'
                 THEN amount ELSE 0.00 END) AS net_paid
    FROM public.payments
    GROUP BY order_id
    ORDER BY order_id;

-- 04. Show the figures checked above alongside the plans.
SELECT COUNT(*) AS attempts, COUNT(DISTINCT order_id) AS covered_orders,
       COUNT(*) FILTER (WHERE payment_status = 'PENDING') AS pending_attempts,
       SUM(amount) FILTER (WHERE payment_status = 'PAID') AS net_paid_rm
FROM public.payments;

COMMIT;
