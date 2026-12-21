-- OmniCommerce 3.9.10 | PostgreSQL development database, seed 42
-- Run this entire file through a dedicated psql session with ON_ERROR_STOP=1.
-- The SHARE lock allows reads and blocks payment writes until ROLLBACK.
-- Do not run while loading payments. No existing index is dropped.
-- Query timings measure warm PostgreSQL execution, excluding client transfer.

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '120s';
SET LOCAL TIME ZONE 'UTC';

-- 1. Require the development identity and the original primary-key-only baseline.
DO $guard$
BEGIN
    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user' THEN
        RAISE EXCEPTION 'Expected the development e-commerce database and role';
    END IF;
END;
$guard$;

LOCK TABLE public.payments IN SHARE MODE;

DO $baseline$
BEGIN
    IF (SELECT COUNT(*) FROM pg_index WHERE indrelid = 'public.payments'::regclass) <> 1
       OR NOT EXISTS (
           SELECT 1 FROM pg_index
           WHERE indrelid = 'public.payments'::regclass
             AND indisprimary AND indisvalid
             AND indexrelid = to_regclass('public.payments_pkey')
       ) THEN
        RAISE EXCEPTION 'Expected only payments_pkey. Inspect existing indexes before benchmarking.';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.payments
        HAVING COUNT(*) = 104757
           AND COUNT(DISTINCT order_id) = 100000
           AND COUNT(*) FILTER (WHERE payment_status = 'PENDING') = 547
           AND COUNT(*) FILTER (WHERE order_id = 'ORD000007') = 2
           AND SUM(amount) FILTER (WHERE payment_status = 'PAID') = 41031813.04
    ) THEN
        RAISE EXCEPTION 'Unexpected payment population. Review 09_verify_payments.sql first.';
    END IF;
END;
$baseline$;

-- Use the same column statistics in every configuration.
ANALYZE public.payments;

SELECT current_database() AS database_name, current_user AS database_user,
       current_setting('server_version') AS pg_version,
       current_setting('block_size') AS block_bytes,
       current_setting('work_mem') AS work_mem,
       pg_size_pretty(pg_relation_size('public.payments')) AS table_size,
       pg_size_pretty(pg_indexes_size('public.payments')) AS baseline_indexes;

SELECT indexname, indexdef FROM pg_indexes
WHERE schemaname = 'public' AND tablename = 'payments'
ORDER BY indexname;

-- 2. Define each workload once so the SQL stays identical between runs.
CREATE TEMP TABLE payment_workloads (
    query_id text PRIMARY KEY,
    expected_rows integer NOT NULL,
    query_sql text NOT NULL
) ON COMMIT DROP;

-- A. Find every attempt for the same order, including a failed first attempt.
INSERT INTO payment_workloads VALUES ('A', 2, $query$
    SELECT payment_id, order_id, amount, payment_method,
           payment_status, created_at, updated_at
    FROM public.payments
    WHERE order_id = 'ORD000007'
    ORDER BY payment_id
$query$);

-- B. Example operations queue. Break timestamp ties with payment_id.
INSERT INTO payment_workloads VALUES ('B', 50, $query$
    SELECT payment_id, order_id, amount, created_at
    FROM public.payments
    WHERE payment_status = 'PENDING'
    ORDER BY created_at, payment_id
    LIMIT 50
$query$);

-- C. Full reconciliation query from src/reconciliation/payment_snapshot.py.
INSERT INTO payment_workloads VALUES ('C', 100000, $query$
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
    ORDER BY order_id
$query$);

-- 3. Save the JSON plans. Keep the trial DDL and timings in one transaction.
CREATE TEMP TABLE payment_measurements (
    phase integer NOT NULL,
    configuration text NOT NULL,
    query_id text NOT NULL,
    run_no integer NOT NULL,
    report jsonb NOT NULL,
    PRIMARY KEY (phase, query_id, run_no)
) ON COMMIT DROP;

DO $benchmark$
DECLARE
    phase_no integer;
    label text;
    workload record;
    trial integer;
    plan_doc jsonb;
BEGIN
    FOR phase_no IN 1..3 LOOP
        IF phase_no = 1 THEN
            label := 'baseline';
        ELSIF phase_no = 2 THEN
            label := 'by_order';
            CREATE INDEX idx_payments_exp_order
                ON public.payments (order_id);
        ELSE
            label := 'by_order_and_pending';
            CREATE INDEX idx_payments_exp_pending
                ON public.payments (created_at, payment_id)
                WHERE payment_status = 'PENDING';
        END IF;

        RAISE NOTICE 'Measuring %', label;
        FOR workload IN SELECT * FROM payment_workloads ORDER BY query_id LOOP
            -- Trial zero warms up this query and is excluded from the report.
            FOR trial IN 0..5 LOOP
                EXECUTE 'EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) '
                        || workload.query_sql
                    INTO plan_doc;

                IF (plan_doc #>> '{0,Plan,Actual Rows}')::integer
                   IS DISTINCT FROM workload.expected_rows THEN
                    RAISE EXCEPTION 'Unexpected output count for query % in %',
                                    workload.query_id, label;
                END IF;

                IF trial > 0 THEN
                    INSERT INTO payment_measurements
                    VALUES (phase_no, label, workload.query_id, trial, plan_doc -> 0);
                END IF;
            END LOOP;
        END LOOP;
    END LOOP;
END;
$benchmark$;

-- 4. Use the root counters because they include the child nodes.
-- Plan node timing is disabled to reduce overhead. Total execution time is retained.
WITH runs AS (
    SELECT phase, configuration, query_id,
           (report ->> 'Execution Time')::numeric AS elapsed_ms,
           (report #>> '{Plan,Actual Rows}')::integer AS output_rows,
           (report #>> '{Plan,Shared Hit Blocks}')::bigint AS hits,
           (report #>> '{Plan,Shared Read Blocks}')::bigint AS reads,
           (report #>> '{Plan,Temp Written Blocks}')::bigint AS temp_writes
    FROM payment_measurements
)
SELECT query_id, configuration, COUNT(*) AS runs,
       MIN(elapsed_ms) AS min_ms,
       percentile_disc(0.5) WITHIN GROUP (ORDER BY elapsed_ms) AS median_ms,
       MAX(elapsed_ms) AS max_ms, MIN(output_rows) AS output_rows,
       ROUND(AVG(hits), 1) AS avg_hits,
       ROUND(AVG(reads), 1) AS avg_reads,
       ROUND(AVG(hits + reads), 1) AS avg_shared_blocks,
       ROUND(AVG(temp_writes), 1) AS avg_temp_writes
FROM runs
GROUP BY query_id, phase, configuration
ORDER BY query_id, phase;

-- 5. Walk the median run's plan from its root down to the scans.
-- "Aggregate" nodes include their actual strategy (e.g. Hashed or Sorted).
WITH RECURSIVE ranked AS (
    SELECT m.*, ROW_NUMBER() OVER (
        PARTITION BY phase, query_id
        ORDER BY (report ->> 'Execution Time')::numeric, run_no
    ) AS time_rank
    FROM payment_measurements AS m
),
nodes AS (
    SELECT phase, configuration, query_id, ARRAY[]::bigint[] AS path,
           report -> 'Plan' AS node
    FROM ranked
    WHERE time_rank = 3
    UNION ALL
    SELECT n.phase, n.configuration, n.query_id, n.path || child.ord,
           child.plan_node
    FROM nodes AS n
    CROSS JOIN LATERAL jsonb_array_elements(n.node -> 'Plans')
        WITH ORDINALITY AS child(plan_node, ord)
)
SELECT query_id, configuration,
       repeat('  ', cardinality(path)) || (node ->> 'Node Type') AS plan_node,
       node ->> 'Strategy' AS strategy,
       node ->> 'Index Name' AS index_name,
       node ->> 'Plan Rows' AS est_rows,
       node ->> 'Actual Rows' AS rows_per_loop,
       node ->> 'Actual Loops' AS loops,
       node ->> 'Rows Removed by Filter' AS filtered_per_loop
FROM nodes
ORDER BY query_id, phase, path;

-- 6. Measure each index separately before discarding the experiment.
SELECT indexrelid::regclass AS index_name,
       pg_relation_size(indexrelid) AS index_bytes,
       pg_size_pretty(pg_relation_size(indexrelid)) AS index_size
FROM pg_index
WHERE indrelid = 'public.payments'::regclass
ORDER BY indexrelid::regclass::text;

ROLLBACK;

-- 7. Confirm that only the original primary key remains.
SELECT indexname, indexdef FROM pg_indexes
WHERE schemaname = 'public' AND tablename = 'payments'
ORDER BY indexname;

SELECT COUNT(*) AS attempts, COUNT(DISTINCT order_id) AS covered_orders,
       SUM(amount) FILTER (WHERE payment_status = 'PAID') AS net_paid_rm
FROM public.payments;
