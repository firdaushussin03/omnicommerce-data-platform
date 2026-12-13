BEGIN;

SET LOCAL TIME ZONE 'UTC';
SET LOCAL lock_timeout = '5s';


-- 01. Verify the database and expected baseline.

DO $$
BEGIN
    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user'
    THEN
        RAISE EXCEPTION 'Unsafe database target.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_index
        WHERE indrelid = 'public.orders'::regclass
          AND NOT indisprimary
    )
    THEN
        RAISE EXCEPTION
            'Unexpected secondary indexes. Inspect the baseline first.';
    END IF;

    IF (SELECT COUNT(*) FROM public.orders) <> 100000
    THEN
        RAISE EXCEPTION 'Unexpected order population.';
    END IF;
END;
$$;


-- 02. Refresh planner statistics.

ANALYZE public.orders;


-- 03. Define the benchmark workload.

CREATE TEMP TABLE benchmark_queries (
    query_name TEXT PRIMARY KEY,
    sql_text TEXT NOT NULL
) ON COMMIT DROP;


INSERT INTO benchmark_queries (query_name, sql_text)
VALUES
(
    'A_customer_history',
    $query$
        SELECT *
        FROM public.orders
        WHERE customer_id = 'CUST01962'
        ORDER BY order_date DESC
    $query$
),
(
    'B_incremental_range',
    $query$
        SELECT *
        FROM public.orders
        WHERE updated_at >= TIMESTAMPTZ '2026-11-30 00:00:00+00'
          AND updated_at < TIMESTAMPTZ '2026-12-01 00:00:00+00'
        ORDER BY updated_at, order_id
    $query$
),
(
    'C_pending_orders',
    $query$
        SELECT *
        FROM public.orders
        WHERE order_status = 'PENDING'
    $query$
),
(
    'D_delivered_orders',
    $query$
        SELECT *
        FROM public.orders
        WHERE order_status = 'DELIVERED'
    $query$
),
(
    'E_latest_customer_orders',
    $query$
        SELECT *
        FROM public.orders
        WHERE customer_id = 'CUST01962'
        ORDER BY order_date DESC
        LIMIT 10
    $query$
),
(
    'F_incremental_page',
    $query$
        SELECT *
        FROM public.orders
        WHERE updated_at >= TIMESTAMPTZ '2026-11-30 00:00:00+00'
          AND updated_at < TIMESTAMPTZ '2026-12-01 00:00:00+00'
        ORDER BY updated_at, order_id
        LIMIT 100
    $query$
);


-- 04. Temporary benchmark result storage.

CREATE TEMP TABLE benchmark_results (
    configuration TEXT NOT NULL,
    query_name TEXT NOT NULL,
    run_number INTEGER NOT NULL,
    plan_document JSONB NOT NULL,

    PRIMARY KEY (
        configuration,
        query_name,
        run_number
    )
) ON COMMIT DROP;


CREATE TEMP TABLE benchmark_index_sizes (
    configuration TEXT NOT NULL,
    index_name TEXT NOT NULL,
    size_bytes BIGINT NOT NULL
) ON COMMIT DROP;


-- 05. Reusable benchmark function.

CREATE FUNCTION pg_temp.run_order_benchmark(
    p_configuration TEXT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    query_record RECORD;
    run_number INTEGER;
    plan_result JSONB;
BEGIN

    -- Record the current index storage.

    INSERT INTO benchmark_index_sizes
    SELECT
        p_configuration,
        index_relation.relname,
        pg_relation_size(index_relation.oid)

    FROM pg_index AS index_info

    JOIN pg_class AS index_relation
        ON index_relation.oid = index_info.indexrelid

    WHERE index_info.indrelid = 'public.orders'::regclass;


    -- Execute each benchmark query.

    FOR query_record IN
        SELECT query_name, sql_text
        FROM benchmark_queries
        ORDER BY query_name
    LOOP

        FOR run_number IN 0..5
        LOOP

            EXECUTE
                'EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '
                || query_record.sql_text

            INTO plan_result;

            -- Exclude the initial warm-up execution.

            IF run_number > 0 THEN

                INSERT INTO benchmark_results (
                    configuration,
                    query_name,
                    run_number,
                    plan_document
                )
                VALUES (
                    p_configuration,
                    query_record.query_name,
                    run_number,
                    plan_result
                );

            END IF;

        END LOOP;

    END LOOP;

END;
$$;


-- ============================================
-- 06. CONFIGURATION A: BASELINE
-- ============================================

\echo 'RUNNING BASELINE BENCHMARK'

SELECT pg_temp.run_order_benchmark('baseline');


-- ============================================
-- 07. CONFIGURATION B: SINGLE-COLUMN INDEXES
-- ============================================

\echo 'CREATING SINGLE-COLUMN INDEXES'

CREATE INDEX idx_orders_bench_customer
ON public.orders (customer_id);

CREATE INDEX idx_orders_bench_updated
ON public.orders (updated_at);

CREATE INDEX idx_orders_bench_status
ON public.orders (order_status);


\echo 'RUNNING SINGLE-COLUMN BENCHMARK'

SELECT pg_temp.run_order_benchmark('single_column');


-- Remove configuration B before testing C.

DROP INDEX public.idx_orders_bench_customer;
DROP INDEX public.idx_orders_bench_updated;
DROP INDEX public.idx_orders_bench_status;


-- ============================================
-- 08. CONFIGURATION C: COMPOSITE AND PARTIAL
-- ============================================

\echo 'CREATING COMPOSITE AND PARTIAL INDEXES'

CREATE INDEX idx_orders_bench_customer_date
ON public.orders (customer_id, order_date DESC);

CREATE INDEX idx_orders_bench_updated_id
ON public.orders (updated_at, order_id);

CREATE INDEX idx_orders_bench_pending
ON public.orders (order_id)
WHERE order_status = 'PENDING';


\echo 'RUNNING COMPOSITE AND PARTIAL BENCHMARK'

SELECT pg_temp.run_order_benchmark('composite_partial');


-- ============================================
-- 09. BENCHMARK RESULT COMPLETENESS
-- ============================================

\echo 'BENCHMARK EXECUTION COUNTS'

SELECT
    configuration,
    COUNT(*) AS measured_executions
FROM benchmark_results
GROUP BY configuration
ORDER BY configuration;


-- ============================================
-- 10. EXECUTION PERFORMANCE SUMMARY
-- ============================================

\echo 'QUERY PERFORMANCE COMPARISON'

WITH measurements AS (

    SELECT
        configuration,
        query_name,

        (plan_document -> 0 ->> 'Execution Time')::NUMERIC
            AS execution_ms,

        (plan_document -> 0 -> 'Plan' ->> 'Actual Rows')::INTEGER
            AS actual_rows,

        COALESCE(
            (plan_document -> 0 -> 'Plan'
                ->> 'Shared Hit Blocks')::INTEGER,
            0
        ) AS shared_hits,

        COALESCE(
            (plan_document -> 0 -> 'Plan'
                ->> 'Shared Read Blocks')::INTEGER,
            0
        ) AS shared_reads

    FROM benchmark_results

)

SELECT
    query_name,
    configuration,
    COUNT(*) AS runs,

    MIN(actual_rows) AS minimum_rows,
    MAX(actual_rows) AS maximum_rows,

    ROUND(MIN(execution_ms), 3) AS minimum_ms,

    ROUND(
        (
            PERCENTILE_CONT(0.5)
            WITHIN GROUP (ORDER BY execution_ms)
        )::NUMERIC,
        3
    ) AS median_ms,

    ROUND(MAX(execution_ms), 3) AS maximum_ms,

    ROUND(
        AVG(shared_hits + shared_reads),
        2
    ) AS avg_buffer_accesses

FROM measurements

GROUP BY query_name, configuration

ORDER BY
    query_name,
    CASE configuration
        WHEN 'baseline' THEN 1
        WHEN 'single_column' THEN 2
        WHEN 'composite_partial' THEN 3
    END;


-- ============================================
-- 11. EXECUTION PLAN COMPARISON
-- ============================================

\echo 'QUERY PLAN COMPARISON'

WITH plans AS (

    SELECT
        configuration,
        query_name,
        plan_document -> 0 -> 'Plan' AS root_plan
    FROM benchmark_results

),

plan_shapes AS (

    SELECT
        configuration,
        query_name,

        CONCAT_WS(
            ' -> ',
            root_plan ->> 'Node Type',
            root_plan #>> '{Plans,0,Node Type}',
            root_plan #>> '{Plans,0,Plans,0,Node Type}',
            root_plan #>> '{Plans,0,Plans,0,Plans,0,Node Type}'
        ) AS plan_shape,

        COALESCE(
            root_plan ->> 'Index Name',
            root_plan #>> '{Plans,0,Index Name}',
            root_plan #>> '{Plans,0,Plans,0,Index Name}',
            root_plan #>> '{Plans,0,Plans,0,Plans,0,Index Name}',
            'None'
        ) AS index_used

    FROM plans

)

SELECT
    query_name,
    configuration,
    plan_shape,
    index_used,
    COUNT(*) AS occurrences

FROM plan_shapes

GROUP BY
    query_name,
    configuration,
    plan_shape,
    index_used

ORDER BY
    query_name,
    configuration,
    plan_shape;


-- ============================================
-- 12. INDEX STORAGE COMPARISON
-- ============================================

\echo 'INDIVIDUAL INDEX STORAGE'

SELECT
    configuration,
    index_name,
    pg_size_pretty(size_bytes) AS index_size,
    size_bytes

FROM benchmark_index_sizes

ORDER BY configuration, index_name;


\echo 'TOTAL MAIN INDEX STORAGE'

SELECT
    configuration,

    pg_size_pretty(
        SUM(size_bytes)::BIGINT
    ) AS total_index_size

FROM benchmark_index_sizes

GROUP BY configuration
ORDER BY configuration;


-- ============================================
-- 13. DISCARD ALL EXPERIMENTAL CHANGES
-- ============================================

ROLLBACK;


-- 14. Verify the final database state.

\echo 'FINAL INDEX INVENTORY'

SELECT
    indexname,
    indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename = 'orders'
ORDER BY indexname;


\echo 'FINAL ORDER COUNT'

SELECT COUNT(*) AS total_orders
FROM public.orders;