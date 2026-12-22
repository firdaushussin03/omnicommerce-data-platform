-- OmniCommerce | PostgreSQL 17 | Development e-commerce baseline
-- Capture counters before the exact row counts. This script itself adds workload.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL statement_timeout = '30s';

DO $guard$
BEGIN
    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user' THEN
        RAISE EXCEPTION 'Expected the development e-commerce database and role.';
    END IF;
END;
$guard$;

-- 1. Server start and database statistics reset can be different times.
SELECT current_database() AS database_name, current_user AS database_user,
       current_setting('server_version') AS server_version,
       now() AS observed_at_utc, pg_postmaster_start_time() AS server_started,
       stats_reset AS database_stats_reset
FROM pg_stat_database
WHERE datname = current_database();

-- 2. Inspect effective settings. A restricted role may see fewer rows.
-- pending_restart indicates a configuration change waiting for a restart.
SELECT name, COALESCE(NULLIF(setting, ''), '(empty)') AS effective_value,
       pending_restart
FROM pg_settings
WHERE name IN ('shared_preload_libraries', 'compute_query_id',
               'pg_stat_statements.track', 'track_counts',
               'track_activities', 'track_io_timing')
ORDER BY name;

-- 3. The package on the server and installation in this database are separate.
-- This query works even when the extension's views do not exist.
SELECT EXISTS (
           SELECT 1 FROM pg_available_extensions
           WHERE name = 'pg_stat_statements'
       ) AS package_available,
       EXISTS (
           SELECT 1 FROM pg_extension
           WHERE extname = 'pg_stat_statements'
       ) AS installed_in_database,
       (SELECT extversion FROM pg_extension
        WHERE extname = 'pg_stat_statements') AS installed_version;

-- 4. Count other sessions without exposing SQL text, addresses or parameters.
-- Zero rows is normal if this is the only client.
SELECT COALESCE(state, '(unknown)') AS session_state,
       COUNT(*) AS other_client_sessions
FROM pg_stat_activity
WHERE datname = current_database()
  AND backend_type = 'client backend'
  AND pid <> pg_backend_pid()
GROUP BY state
ORDER BY session_state;

-- 5. Cumulative scans, estimates and the most recent statistics collection.
SELECT relname AS table_name, seq_scan, idx_scan, n_live_tup, n_dead_tup,
       last_analyze, last_autoanalyze
FROM pg_stat_user_tables
WHERE schemaname = 'public'
  AND relname IN ('products', 'orders', 'order_items', 'payments')
ORDER BY relname;

-- 6. Index scans are cumulative. A zero alone cannot justify removing an index.
SELECT relname AS table_name, indexrelname AS index_name,
       idx_scan, idx_tup_read, idx_tup_fetch,
       pg_size_pretty(pg_relation_size(indexrelid)) AS index_size
FROM pg_stat_user_indexes
WHERE schemaname = 'public'
  AND relname IN ('products', 'orders', 'order_items', 'payments')
ORDER BY relname, indexrelname;

-- 7. Exact counts for the same PostgreSQL snapshot. No joins across grains.
SELECT (SELECT COUNT(*) FROM public.products) AS products,
       (SELECT COUNT(*) FROM public.orders) AS orders,
       (SELECT COUNT(*) FROM public.order_items) AS order_items,
       (SELECT COUNT(*) FROM public.payments) AS payments;

COMMIT;
