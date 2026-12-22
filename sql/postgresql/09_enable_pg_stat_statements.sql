-- One-time development migration. Apply manually after preloading the module.
-- Run from psql with ON_ERROR_STOP=1. No monitoring counters are reset.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
SET LOCAL search_path = pg_catalog;

DO $guard$
BEGIN
    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user' THEN
        RAISE EXCEPTION 'Expected the development e-commerce database and role.';
    END IF;
    IF current_setting('pg_stat_statements.track', true) IS NULL
       OR current_setting('pg_stat_statements.track', true) = 'none' THEN
        RAISE EXCEPTION 'Check shared_preload_libraries and pg_stat_statements.track first.';
    END IF;
    IF current_setting('compute_query_id') NOT IN ('auto', 'on') THEN
        RAISE EXCEPTION 'Expected compute_query_id to be auto or on.';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_extension
        WHERE extname = 'pg_stat_statements'
          AND extnamespace <> 'public'::regnamespace
    ) THEN
        RAISE EXCEPTION 'Existing extension is outside public. Review before proceeding.';
    END IF;
END;
$guard$;

CREATE EXTENSION IF NOT EXISTS pg_stat_statements WITH SCHEMA public;

-- Reading the view also checks that the server module is usable.
SELECT extversion AS extension_version,
       current_setting('pg_stat_statements.track') AS tracking,
       (SELECT COUNT(*) FROM public.pg_stat_statements
        WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database()))
           AS recorded_statement_groups
FROM pg_extension
WHERE extname = 'pg_stat_statements';

COMMIT;
