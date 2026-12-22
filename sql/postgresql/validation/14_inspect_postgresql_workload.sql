-- PostgreSQL 17. Run this read-only inspection before the controlled workload.
-- Statistics are cumulative. The inspection itself also generates activity.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY;
SET LOCAL statement_timeout = '60s';
SET LOCAL TIME ZONE 'UTC';
SET LOCAL search_path = pg_catalog;

DO $guard$
BEGIN
    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user' THEN
        RAISE EXCEPTION 'Expected the development e-commerce database and role.';
    END IF;
    IF COALESCE(current_setting('pg_stat_statements.track', true), 'none')
       NOT IN ('top', 'all') THEN
        RAISE EXCEPTION 'Check statement tracking before continuing.';
    END IF;
END;
$guard$;

-- 1. The extension's last full reset differs from the database statistics reset.
-- dealloc counts eviction events when the tracked statement table fills up.
SELECT current_database() AS database_name, current_user AS observed_role,
       pg_postmaster_start_time() AS server_started_utc,
       stats_reset AS statements_reset_utc, dealloc,
       current_setting('block_size') AS block_bytes,
       current_setting('track_io_timing') AS io_timing
FROM public.pg_stat_statements_info;

-- 2. Compare top-level groups for this role in this database only.
-- Return a label instead of raw SQL. Labels describe text, not a parser's
-- understanding of every table touched. A group can have several ranks.
WITH activity AS (
    SELECT queryid, stats_since, calls, rows AS result_rows,
           total_exec_time, mean_exec_time, shared_blks_hit, shared_blks_read,
           temp_blks_read, temp_blks_written,
           CASE
               WHEN query ~* 'pg_stat|pg_class|pg_extension|pg_settings' THEN 'diagnostics'
               WHEN query ~* 'WITH oc_history AS' THEN 'A history'
               WHEN query ~* 'WITH oc_pending AS' THEN 'B pending'
               WHEN query ~* 'WITH oc_paid AS' THEN 'C paid'
               WHEN query ~* 'public[.]products' THEN 'includes products'
               WHEN query ~* 'public[.]payments' THEN 'includes payments'
               WHEN query ~* 'public[.]order_items' THEN 'includes items'
               WHEN query ~* 'public[.]orders' THEN 'includes orders'
               ELSE 'other'
           END AS label
    FROM public.pg_stat_statements
    WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
      AND userid = (SELECT oid FROM pg_roles WHERE rolname = current_user)
      AND toplevel AND calls > 0
), ranked AS (
    SELECT *,
           ROW_NUMBER() OVER (ORDER BY total_exec_time DESC, queryid) AS total_rank,
           ROW_NUMBER() OVER (ORDER BY calls DESC, queryid) AS call_rank,
           ROW_NUMBER() OVER (ORDER BY mean_exec_time DESC, queryid) AS mean_rank
    FROM activity
)
SELECT queryid, label, total_rank, call_rank, mean_rank, calls, result_rows,
       ROUND(total_exec_time::numeric, 3) AS total_ms,
       ROUND(mean_exec_time::numeric, 3) AS mean_ms,
       shared_blks_hit AS hits, shared_blks_read AS reads,
       temp_blks_read AS temp_read, temp_blks_written AS temp_written,
       stats_since AS measured_since_utc
FROM ranked
WHERE LEAST(total_rank, call_rank, mean_rank) <= 5
ORDER BY total_rank;

-- 3. Distinguish the activity estimate, catalog estimate and exact count.
-- reltuples = -1 means PostgreSQL has no catalog row estimate yet.
SELECT s.relname, s.n_live_tup, s.n_dead_tup, c.reltuples AS catalog_estimate,
       c.relpages, s.n_mod_since_analyze, s.last_analyze, s.last_autoanalyze,
       (SELECT COUNT(*) FROM public.products) AS actual_products,
       (SELECT COUNT(*) FROM public.products WHERE is_active) AS actual_active,
       (SELECT COUNT(*) FROM pg_stats WHERE schemaname = 'public'
        AND tablename = 'products' AND attname = 'is_active') AS activity_column_stats
FROM pg_stat_user_tables AS s
JOIN pg_class AS c ON c.oid = s.relid
WHERE s.schemaname = 'public' AND s.relname = 'products';

-- 4. Read the scan node's estimated rows and actual rows. Compare to actual_active.
-- EXPLAIN ANALYZE executes this SELECT. It does not refresh planner statistics.
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
SELECT product_id, unit_price
FROM public.products
WHERE is_active;

-- 5. Test a possible explanation for the previous index counter changes.
-- Inspect the scan under the Aggregate. If index-only, also read Heap Fetches.
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
SELECT COUNT(*) FROM public.payments WHERE order_id = 'ORD000007';

COMMIT;
