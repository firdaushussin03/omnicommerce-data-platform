-- Step 3.11.1 | PostgreSQL 17 | Development ecommerce_user on port 5439.
-- Execute with psql -X -v ON_ERROR_STOP=1. No extensions required.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL statement_timeout = '30s';
SET LOCAL lock_timeout = '5s';
SET LOCAL search_path = pg_catalog;

-- P0. Check the target before inspecting the development schema.
DO $guard$
BEGIN
    IF current_database() <> 'omnicommerce_ecommerce'
       OR current_user <> 'ecommerce_user' THEN
        RAISE EXCEPTION 'Unexpected e-commerce database or account.';
    END IF;
END;
$guard$;

SELECT current_database() AS database_name, current_user AS account_name,
       current_setting('server_version') AS server_version,
       current_setting('transaction_read_only') AS read_only,
       current_setting('is_superuser') AS is_superuser,
       current_timestamp AS observed_utc;

-- P1. Effective table privileges for this connection only.
WITH expected(table_name) AS (
    VALUES ('products'), ('orders'), ('order_items'), ('payments')
)
SELECT e.table_name, COALESCE(c.relkind::text, 'MISSING') AS relation_kind,
       pg_get_userbyid(c.relowner) AS table_owner,
       has_table_privilege(c.oid, 'SELECT') AS can_select,
       has_table_privilege(c.oid, 'INSERT') AS can_insert,
       has_table_privilege(c.oid, 'UPDATE') AS can_update,
       has_table_privilege(c.oid, 'DELETE') AS can_delete
FROM expected AS e
LEFT JOIN pg_class AS c
  ON c.relnamespace = 'public'::regnamespace AND c.relname = e.table_name
ORDER BY e.table_name;

-- P2. Capture exact declared types, including numeric precision and scale.
SELECT c.relname AS table_name, a.attnum AS position_number,
       a.attname AS column_name, format_type(a.atttypid, a.atttypmod) AS column_type,
       a.attnotnull AS not_null, pg_get_expr(d.adbin, d.adrelid) AS default_expr
FROM pg_class AS c
JOIN pg_attribute AS a ON a.attrelid = c.oid
LEFT JOIN pg_attrdef AS d ON d.adrelid = c.oid AND d.adnum = a.attnum
WHERE c.relnamespace = 'public'::regnamespace
  AND c.relname IN ('products', 'orders', 'order_items', 'payments')
  AND a.attnum > 0 AND NOT a.attisdropped
ORDER BY c.relname, a.attnum;

-- P3. Primary, foreign, unique and check constraints.
SELECT c.relname AS table_name, k.conname AS constraint_name,
       k.convalidated AS validated, pg_get_constraintdef(k.oid) AS definition
FROM pg_constraint AS k
JOIN pg_class AS c ON c.oid = k.conrelid
WHERE c.relnamespace = 'public'::regnamespace
  AND c.relname IN ('products', 'orders', 'order_items', 'payments')
  AND k.contype IN ('p', 'f', 'u', 'c')
ORDER BY c.relname, k.conname;

-- P4. A unique index may exist independently of a named constraint.
SELECT c.relname AS table_name, i.indisvalid AS valid, i.indisready AS ready,
       pg_get_indexdef(i.indexrelid) AS definition
FROM pg_index AS i
JOIN pg_class AS c ON c.oid = i.indrelid
WHERE c.relnamespace = 'public'::regnamespace
  AND c.relname IN ('products', 'orders', 'order_items', 'payments')
ORDER BY c.relname, i.indexrelid::regclass::text;

-- P5. Application triggers only. Foreign key machinery is internal.
SELECT c.relname AS table_name, t.tgname AS trigger_name,
       t.tgenabled AS enabled_mode, t.tgfoid::regprocedure AS trigger_function
FROM pg_trigger AS t
JOIN pg_class AS c ON c.oid = t.tgrelid
WHERE c.relnamespace = 'public'::regnamespace
  AND c.relname IN ('products', 'orders', 'order_items', 'payments')
  AND NOT t.tgisinternal
ORDER BY c.relname, t.tgname;

-- P6. Independent counts avoid multiplying line items by payment attempts.
SELECT (SELECT COUNT(*) FROM public.products) AS products,
       (SELECT COUNT(*) FROM public.orders) AS orders,
       (SELECT COUNT(*) FROM public.order_items) AS order_items,
       (SELECT COUNT(*) FROM public.payments) AS payments;

-- P7. Assess potential change timestamps and ties for transactional tables.
-- Extra rows are non-null rows beyond the first at each shared timestamp.
SELECT 'orders' AS table_name, MIN(updated_at) AS earliest_update,
       MAX(updated_at) AS latest_update,
       COUNT(*) - COUNT(updated_at) AS null_updates,
       COUNT(updated_at) - COUNT(DISTINCT updated_at) AS extra_rows_at_shared_times,
       COUNT(*) FILTER (WHERE updated_at < order_date) AS reversed_times
FROM public.orders
UNION ALL
SELECT 'payments', MIN(updated_at), MAX(updated_at),
       COUNT(*) - COUNT(updated_at),
       COUNT(updated_at) - COUNT(DISTINCT updated_at),
       COUNT(*) FILTER (WHERE updated_at < created_at)
FROM public.payments;

-- P8. Record current configuration only. No logical replication setup.
SELECT name, setting, pending_restart
FROM pg_settings
WHERE name IN ('wal_level', 'max_replication_slots', 'max_wal_senders')
ORDER BY name;

COMMIT;
