-- Step 3.11.1 | MySQL 8.4 | Development crm_user on port 3307.
-- Use a fresh connection. This inventory returns metadata and counts only.
SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;
START TRANSACTION READ ONLY;

-- M0. Confirm the target. Discard all results if target_check is WRONG TARGET.
SELECT DATABASE() AS database_name, CURRENT_USER() AS account_name,
       VERSION() AS server_version, UTC_TIMESTAMP() AS observed_utc,
       CASE WHEN DATABASE() = 'omnicommerce_crm'
                 AND SUBSTRING_INDEX(CURRENT_USER(), '@', 1) = 'crm_user'
            THEN 'EXPECTED' ELSE 'WRONG TARGET' END AS target_check;

-- M1. Check what is actually deployed, including missing source tables.
WITH expected AS (
    SELECT 'customers' AS table_name
    UNION ALL SELECT 'customer_addresses'
)
SELECT e.table_name, COALESCE(t.TABLE_TYPE, 'MISSING OR HIDDEN') AS table_type,
       t.ENGINE, t.TABLE_COLLATION
FROM expected AS e
LEFT JOIN information_schema.TABLES AS t
  ON t.TABLE_SCHEMA = DATABASE() AND t.TABLE_NAME = e.table_name
ORDER BY e.table_name;

-- M2. Column definitions and current column privileges. No user data or grants.
SELECT TABLE_NAME, ORDINAL_POSITION, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE,
       COLUMN_DEFAULT, EXTRA, PRIVILEGES
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('customers', 'customer_addresses')
ORDER BY TABLE_NAME, ORDINAL_POSITION;

-- M3. Keep each key column in order. A CHECK has no key column.
SELECT tc.TABLE_NAME, tc.CONSTRAINT_NAME, tc.CONSTRAINT_TYPE, tc.ENFORCED,
       k.ORDINAL_POSITION, k.COLUMN_NAME, k.REFERENCED_TABLE_SCHEMA,
       k.REFERENCED_TABLE_NAME, k.REFERENCED_COLUMN_NAME,
       r.DELETE_RULE, r.UPDATE_RULE, cc.CHECK_CLAUSE
FROM information_schema.TABLE_CONSTRAINTS AS tc
LEFT JOIN information_schema.KEY_COLUMN_USAGE AS k
  ON k.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
 AND k.TABLE_NAME = tc.TABLE_NAME AND k.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
 AND tc.CONSTRAINT_TYPE IN ('PRIMARY KEY', 'UNIQUE', 'FOREIGN KEY')
LEFT JOIN information_schema.REFERENTIAL_CONSTRAINTS AS r
  ON r.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
 AND r.TABLE_NAME = tc.TABLE_NAME AND r.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
 AND tc.CONSTRAINT_TYPE = 'FOREIGN KEY'
LEFT JOIN information_schema.CHECK_CONSTRAINTS AS cc
  ON cc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
 AND cc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME AND tc.CONSTRAINT_TYPE = 'CHECK'
WHERE tc.TABLE_SCHEMA = DATABASE()
  AND tc.TABLE_NAME IN ('customers', 'customer_addresses')
ORDER BY tc.TABLE_NAME, tc.CONSTRAINT_NAME, k.ORDINAL_POSITION;

-- M4. Preserve actual column order in composite indexes.
SELECT TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME,
       NON_UNIQUE, INDEX_TYPE, IS_VISIBLE
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('customers', 'customer_addresses')
ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX;

-- M5. A timestamp default alone does not prove updates are tracked.
SELECT EVENT_OBJECT_TABLE, TRIGGER_NAME, ACTION_TIMING, EVENT_MANIPULATION
FROM information_schema.TRIGGERS
WHERE TRIGGER_SCHEMA = DATABASE()
  AND EVENT_OBJECT_TABLE IN ('customers', 'customer_addresses')
ORDER BY EVENT_OBJECT_TABLE, TRIGGER_NAME;

-- M6. Initial seed controls. Count the parent separately to avoid join fan-out.
SELECT (SELECT COUNT(*) FROM customers) AS customers,
       COUNT(*) AS customer_addresses,
       COUNT(DISTINCT c.customer_id) AS covered_customers,
       COUNT(*) - COUNT(c.customer_id) AS orphan_addresses
FROM customer_addresses AS a
LEFT JOIN customers AS c ON c.customer_id = a.customer_id;

-- M7. A creation time identifies when a customer registered.
SELECT COUNT(*) - COUNT(created_at) AS null_created_at,
       MIN(created_at) AS first_registration,
       MAX(created_at) AS last_registration,
       COUNT(created_at) - COUNT(DISTINCT created_at) AS extra_rows_at_shared_times
FROM customers;

COMMIT;
