-- Development verification for psql. Backslash commands run in the psql client.
-- Run with -X -v ON_ERROR_STOP=1 in a new session.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL search_path = pg_catalog;

DO $guard$
BEGIN
    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user' THEN
        RAISE EXCEPTION 'Expected the development e-commerce database and role.';
    END IF;
    IF current_setting('track_activities') <> 'on' THEN
        RAISE EXCEPTION 'This probe requires track_activities.';
    END IF;
END;
$guard$;

SELECT current_database() AS database_name, current_user AS database_user,
       current_setting('shared_preload_libraries') AS preload,
       current_setting('compute_query_id') AS query_ids,
       current_setting('pg_stat_statements.track') AS tracking,
       extversion AS extension_version
FROM pg_extension
WHERE extname = 'pg_stat_statements';

-- A. Count each table separately. These are the initial synthetic controls.
SELECT (SELECT COUNT(*) FROM public.products) AS products,
       (SELECT COUNT(*) FROM public.orders) AS orders,
       (SELECT COUNT(*) FROM public.order_items) AS order_items,
       (SELECT COUNT(*) FROM public.payments) AS payments
\gset counts_

SELECT :counts_products AS products, :counts_orders AS orders,
       :counts_order_items AS order_items, :counts_payments AS payments;

SELECT (:counts_products = 1000 AND :counts_orders = 100000
        AND :counts_order_items = 245070 AND :counts_payments = 104757) AS counts_ok
\gset
\if :counts_ok
    \echo PASS - All four initial row counts match.
\else
    DO $$ BEGIN RAISE EXCEPTION 'Initial counts changed. Check the data volume and snapshot.'; END $$;
\endif

-- B. The first run finds the numeric ID of this exact query in our session.
-- The scalar subquery checks both attempts for the known retry order.
-- psql stores the one-row result as variables with the prefix probe_.
SELECT query_id, (SELECT COUNT(*) FROM public.payments
                  WHERE order_id = 'ORD000007') AS attempts
FROM pg_stat_activity
WHERE pid = pg_backend_pid()
\gset probe_

\if :{?probe_query_id}
    \echo Probe query ID = :probe_query_id
\else
    DO $$ BEGIN RAISE EXCEPTION 'No query ID. Check the server settings.'; END $$;
\endif

-- C. Restrict the measurement to this database, role and top-level query.
-- The first measurement includes the discovery call and any earlier runs.
SELECT calls FROM public.pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND userid = (SELECT oid FROM pg_roles WHERE rolname = current_user)
  AND toplevel AND queryid = :'probe_query_id'::bigint
\gset before_

-- D. Repeat exactly the same query. No counters are cleared.
SELECT query_id, (SELECT COUNT(*) FROM public.payments
                  WHERE order_id = 'ORD000007') AS attempts
FROM pg_stat_activity
WHERE pid = pg_backend_pid()
\gset repeat_

SELECT calls FROM public.pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND userid = (SELECT oid FROM pg_roles WHERE rolname = current_user)
  AND toplevel AND queryid = :'probe_query_id'::bigint
\gset after_

SELECT :before_calls AS calls_before, :after_calls AS calls_after,
       :after_calls - :before_calls AS additional_calls, :repeat_attempts AS attempts;

SELECT (:after_calls > :before_calls AND :probe_attempts = 2
        AND :repeat_attempts = 2) AS probe_ok
\gset
\if :probe_ok
    \echo PASS - Statement calls increased and both payment attempts were found.
\else
    DO $$ BEGIN RAISE EXCEPTION 'Review statement tracking and the retry order.'; END $$;
\endif
COMMIT;
