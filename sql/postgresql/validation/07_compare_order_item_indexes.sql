BEGIN;

SET LOCAL TIME ZONE 'UTC';
SET LOCAL lock_timeout = '5s';


-- 01. Protect the benchmark environment.

DO $$
BEGIN
    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user'
    THEN
        RAISE EXCEPTION
            'Unexpected database identity for benchmark.';
    END IF;
END;
$$;


-- Prevent concurrent writes during the controlled experiment.

LOCK TABLE public.order_items IN SHARE MODE;


-- 02. Verify the intended baseline.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_index
        WHERE indrelid = 'public.order_items'::regclass
          AND NOT indisprimary
    ) THEN
        RAISE EXCEPTION
            'Benchmark requires the primary-key-only baseline.';
    END IF;

    IF (
        SELECT COUNT(*)
        FROM public.order_items
    ) <> 245070 THEN
        RAISE EXCEPTION
            'Unexpected order item population.';
    END IF;
END;
$$;


-- 03. Refresh optimizer statistics.

ANALYZE public.order_items;


-- 04. Baseline storage measurements.

SELECT
    pg_size_pretty(
        pg_relation_size('public.order_items')
    ) AS main_table_size,

    pg_size_pretty(
        pg_indexes_size('public.order_items')
    ) AS baseline_indexes_size,

    pg_size_pretty(
        pg_total_relation_size('public.order_items')
    ) AS baseline_total_size;


-- 05. Temporary benchmark result storage.

CREATE TEMP TABLE item_benchmark_results (
    configuration TEXT NOT NULL,
    query_id TEXT NOT NULL,
    run_number INTEGER NOT NULL,
    plan_json JSONB NOT NULL
) ON COMMIT DROP;


-- 06. Execute both benchmark configurations.

DO $benchmark$
DECLARE
    configuration_name TEXT;
    query_record RECORD;
    plan_result JSONB;

BEGIN

    FOR configuration_number IN 1..2 LOOP

        IF configuration_number = 1 THEN

            configuration_name := 'baseline';

        ELSE

            configuration_name := 'candidate';

            CREATE UNIQUE INDEX idx_order_items_exp_order_product
                ON public.order_items (
                    order_id,
                    product_id
                );

            CREATE INDEX idx_order_items_exp_product
                ON public.order_items (product_id);

        END IF;

        RAISE NOTICE
            'Running configuration: %',
            configuration_name;

        FOR query_record IN

            SELECT *
            FROM (
                VALUES
                (
                    'A',
                    $query$
                        SELECT
                            order_item_id,
                            order_id,
                            product_id,
                            quantity,
                            unit_price
                        FROM public.order_items
                        WHERE order_id = 'ORD000001'
                        ORDER BY product_id
                    $query$
                ),
                (
                    'B',
                    $query$
                        SELECT
                            COUNT(*) AS item_lines,
                            SUM(quantity) AS total_units,
                            SUM(quantity * unit_price)
                                AS total_order_value
                        FROM public.order_items
                        WHERE product_id = 'PROD00491'
                    $query$
                ),
                (
                    'C',
                    $query$
                        SELECT
                            order_id,
                            COUNT(*) AS item_count,
                            SUM(quantity) AS total_units,
                            SUM(quantity * unit_price)
                                AS order_value
                        FROM public.order_items
                        GROUP BY order_id
                    $query$
                )
            ) AS benchmark_queries(query_id, query_sql)

            ORDER BY query_id

        LOOP

            FOR run_number IN 0..5 LOOP

                EXECUTE format(
                    'EXPLAIN (
                        ANALYZE,
                        BUFFERS,
                        TIMING OFF,
                        FORMAT JSON
                    ) %s',
                    query_record.query_sql
                )
                INTO plan_result;

                -- Run zero is a warm-up.
                -- Only runs one through five are recorded.

                IF run_number > 0 THEN

                    INSERT INTO item_benchmark_results (
                        configuration,
                        query_id,
                        run_number,
                        plan_json
                    )
                    VALUES (
                        configuration_name,
                        query_record.query_id,
                        run_number,
                        plan_result
                    );

                END IF;

            END LOOP;

        END LOOP;

    END LOOP;

END;
$benchmark$;


-- 07. Summarize execution time and buffer access.

WITH measurements AS (
    SELECT
        configuration,
        query_id,
        run_number,

        (
            plan_json -> 0 ->> 'Execution Time'
        )::NUMERIC AS execution_ms,

        (
            plan_json -> 0 -> 'Plan' ->> 'Actual Rows'
        )::BIGINT AS actual_rows,

        COALESCE(
            (
                plan_json -> 0 -> 'Plan'
                ->> 'Shared Hit Blocks'
            )::BIGINT,
            0
        ) AS shared_hits,

        COALESCE(
            (
                plan_json -> 0 -> 'Plan'
                ->> 'Shared Read Blocks'
            )::BIGINT,
            0
        ) AS shared_reads

    FROM item_benchmark_results
)

SELECT
    query_id,
    configuration,

    COUNT(*) AS measured_runs,

    ROUND(MIN(execution_ms), 3)
        AS minimum_ms,

    ROUND(
        (
            PERCENTILE_CONT(0.5)
            WITHIN GROUP (ORDER BY execution_ms)
        )::NUMERIC,
        3
    ) AS median_ms,

    ROUND(MAX(execution_ms), 3)
        AS maximum_ms,

    MIN(actual_rows) AS minimum_rows,
    MAX(actual_rows) AS maximum_rows,

    ROUND(AVG(shared_hits), 1)
        AS average_shared_hits,

    ROUND(AVG(shared_reads), 1)
        AS average_shared_reads,

    ROUND(
        AVG(shared_hits + shared_reads),
        1
    ) AS average_shared_buffers

FROM measurements

GROUP BY
    query_id,
    configuration

ORDER BY
    query_id,
    configuration;


-- 08. Inspect the complete execution plan tree
-- for the first measured execution of each configuration.

WITH RECURSIVE plan_nodes AS (

    SELECT
        configuration,
        query_id,
        ARRAY[]::BIGINT[] AS node_path,
        plan_json -> 0 -> 'Plan' AS node

    FROM item_benchmark_results

    WHERE run_number = 1

    UNION ALL

    SELECT
        parent.configuration,
        parent.query_id,
        parent.node_path || child.position,
        child.plan

    FROM plan_nodes AS parent

    CROSS JOIN LATERAL jsonb_array_elements(
        COALESCE(
            parent.node -> 'Plans',
            '[]'::JSONB
        )
    ) WITH ORDINALITY AS child(plan, position)

)

SELECT
    query_id,
    configuration,

    STRING_AGG(
        (node ->> 'Node Type')
        ||
        COALESCE(
            ' [' || (node ->> 'Index Name') || ']',
            ''
        ),
        ' | '
        ORDER BY node_path
    ) AS plan_nodes_preorder

FROM plan_nodes

GROUP BY
    query_id,
    configuration

ORDER BY
    query_id,
    configuration;


-- 09. Inspect candidate index sizes.

SELECT
    indexrelid::regclass AS index_name,

    pg_relation_size(indexrelid)
        AS index_bytes,

    pg_size_pretty(
        pg_relation_size(indexrelid)
    ) AS index_size

FROM pg_index

WHERE indrelid = 'public.order_items'::regclass

ORDER BY index_name;


-- 10. Combined storage with candidate indexes.

SELECT
    pg_size_pretty(
        pg_relation_size('public.order_items')
    ) AS main_table_size,

    pg_size_pretty(
        pg_indexes_size('public.order_items')
    ) AS candidate_indexes_size,

    pg_size_pretty(
        pg_total_relation_size('public.order_items')
    ) AS candidate_total_size;


-- 11. Roll back experimental indexes.

ROLLBACK;


-- 12. Verify the original index inventory.

SELECT
    indexname,
    indexdef

FROM pg_indexes

WHERE schemaname = 'public'
  AND tablename = 'order_items'

ORDER BY indexname;


-- 13. Verify the original population and financial totals.

SELECT
    COUNT(*) AS total_items,
    SUM(quantity) AS total_units,
    SUM(quantity * unit_price) AS total_order_value

FROM public.order_items;