-- Run through psql -X -v ON_ERROR_STOP=1 on the initial development snapshot.
-- Keep other workload runners idle. No monitoring resets or writes are needed.
-- All calls count, including the first call. This is not a cold-cache test.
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
        RAISE EXCEPTION 'Statement tracking is unavailable.';
    END IF;
END;
$guard$;

-- 1. Keep the small before snapshot in a psql variable. Only numeric metrics,
-- entry start times and IDs are retained. Never copy raw workload SQL.
SELECT COALESCE(stats_reset::text, 'unset') AS reset_marker, dealloc
FROM public.pg_stat_statements_info
\gset start_

SELECT COALESCE(jsonb_agg(to_jsonb(b)), '[]'::jsonb) AS baseline
FROM (
    SELECT queryid, stats_since, calls, rows AS returned, total_exec_time,
           shared_blks_hit, shared_blks_read, temp_blks_read, temp_blks_written
    FROM public.pg_stat_statements
    WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
      AND userid = (SELECT oid FROM pg_roles WHERE rolname = current_user)
      AND toplevel AND query ~* '^[[:space:]]*WITH oc_(history|pending|paid) AS'
) AS b
\gset

-- 2. The first backslash-g executes the query. Each following one repeats it.
-- /dev/null suppresses printed rows for repeated calls, not their execution.
\echo A - Five payment history lookups for the retry order
WITH oc_history AS (
    SELECT payment_id, payment_status, payment_method, amount
    FROM public.payments
    WHERE order_id = 'ORD000007'
)
SELECT * FROM oc_history ORDER BY payment_id
\g
\g /dev/null
\g /dev/null
\g /dev/null
\g /dev/null

\echo B - Three work queues with the 50 oldest pending attempts
WITH oc_pending AS (
    SELECT payment_id, order_id, created_at, amount
    FROM public.payments
    WHERE payment_status = 'PENDING'
)
SELECT * FROM oc_pending ORDER BY created_at, payment_id LIMIT 50
\g /dev/null
\g /dev/null
\g /dev/null

\echo C - Two financial summaries of paid attempts only
WITH oc_paid AS (
    SELECT order_id, amount
    FROM public.payments
    WHERE payment_status = 'PAID'
)
SELECT COUNT(*) AS paid_attempts, COUNT(DISTINCT order_id) AS paid_orders,
       SUM(amount) AS net_paid_rm
FROM oc_paid
\g
\g /dev/null

-- 3. Match entries by query ID within the same database, role and level.
-- PostgreSQL retains representative SQL text. If a label is unavailable or
-- the counters moved unexpectedly, mark that case for review.
WITH expected(label, expected_calls, expected_rows) AS (
    VALUES ('history', 5, 10), ('pending', 3, 150), ('paid', 2, 2)
), earlier AS (
    SELECT * FROM jsonb_to_recordset(:'baseline'::jsonb) AS b(
        queryid bigint, stats_since timestamptz, calls bigint, returned bigint,
        total_exec_time double precision, shared_blks_hit bigint,
        shared_blks_read bigint, temp_blks_read bigint, temp_blks_written bigint
    )
), current_metrics AS (
    SELECT substring(lower(query) FROM '^[[:space:]]*with oc_(history|pending|paid) as') AS label,
           queryid, stats_since, calls, rows AS returned, total_exec_time,
           shared_blks_hit, shared_blks_read, temp_blks_read, temp_blks_written
    FROM public.pg_stat_statements
    WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
      AND userid = (SELECT oid FROM pg_roles WHERE rolname = current_user)
      AND toplevel AND query ~* '^[[:space:]]*WITH oc_(history|pending|paid) AS'
), delta AS (
    SELECT a.label, a.queryid,
           a.calls - COALESCE(b.calls, 0) AS calls,
           a.returned - COALESCE(b.returned, 0) AS result_rows,
           a.total_exec_time - COALESCE(b.total_exec_time, 0) AS elapsed_ms,
           a.shared_blks_hit - COALESCE(b.shared_blks_hit, 0) AS hits,
           a.shared_blks_read - COALESCE(b.shared_blks_read, 0) AS reads,
           a.temp_blks_read - COALESCE(b.temp_blks_read, 0) AS temp_read,
           a.temp_blks_written - COALESCE(b.temp_blks_written, 0) AS temp_written,
           b.queryid IS NULL OR b.stats_since = a.stats_since AS continuous
    FROM current_metrics AS a
    LEFT JOIN earlier AS b USING (queryid)
)
SELECT e.label, d.queryid, d.calls, d.result_rows,
       ROUND(d.elapsed_ms::numeric, 3) AS total_ms,
       ROUND((d.elapsed_ms / NULLIF(d.calls, 0))::numeric, 3) AS mean_ms,
       d.hits, d.reads, d.temp_read, d.temp_written,
       CASE WHEN d.calls = e.expected_calls AND d.result_rows = e.expected_rows
                  AND d.continuous AND COALESCE(i.stats_reset::text, 'unset') = :'start_reset_marker'
                  AND i.dealloc = :start_dealloc
                  AND COUNT(*) OVER (PARTITION BY e.label) = 1
            THEN 'PASS' ELSE 'REVIEW' END AS measurement
FROM expected AS e
LEFT JOIN delta AS d ON d.label = e.label AND (d.calls <> 0 OR NOT d.continuous)
CROSS JOIN public.pg_stat_statements_info AS i
ORDER BY e.label;

-- PASS covers the measurement window and result sizes only. Inspect C's amount
-- separately. A REVIEW row can coexist with a successful psql exit code.
COMMIT;
