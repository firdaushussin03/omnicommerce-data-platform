-- OmniCommerce | MySQL 8.4 | Development CRM baseline
-- Run in a fresh connection to omnicommerce_crm as crm_user.
-- Only the current transaction uses these settings.
SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;
START TRANSACTION READ ONLY;

-- 1. Check the target before interpreting any results.
SELECT DATABASE() AS database_name, CURRENT_USER() AS database_user,
       VERSION() AS server_version, UTC_TIMESTAMP() AS observed_at_utc,
       CASE WHEN DATABASE() = 'omnicommerce_crm'
                 AND SUBSTRING_INDEX(CURRENT_USER(), '@', 1) = 'crm_user'
            THEN 'EXPECTED' ELSE 'WRONG TARGET' END AS target_check;

-- 2. Server-level availability and capacity. No grants or settings are changed.
SHOW GLOBAL VARIABLES WHERE Variable_name IN (
    'performance_schema', 'performance_schema_digests_size',
    'performance_schema_max_digest_length', 'slow_query_log'
);
SHOW GLOBAL STATUS WHERE Variable_name IN ('Uptime', 'Performance_schema_digest_lost');

-- 3. Check metadata visibility without requiring direct reads of diagnostics.
-- A hidden object may exist. Visibility alone does not guarantee SELECT access.
WITH wanted AS (
    SELECT 'performance_schema' AS schema_name, 'setup_consumers' AS object_name
    UNION ALL
    SELECT 'performance_schema', 'events_statements_summary_by_digest'
    UNION ALL
    SELECT 'performance_schema', 'table_io_waits_summary_by_index_usage'
    UNION ALL
    SELECT 'sys', 'statement_analysis'
    UNION ALL
    SELECT 'sys', 'schema_index_statistics'
)
SELECT w.schema_name, w.object_name,
       CASE WHEN t.TABLE_NAME IS NULL THEN 'NOT VISIBLE'
            ELSE 'VISIBLE' END AS metadata_visibility
FROM wanted AS w
LEFT JOIN information_schema.TABLES AS t
    ON t.TABLE_SCHEMA = w.schema_name AND t.TABLE_NAME = w.object_name
ORDER BY w.schema_name, w.object_name;

-- 4. InnoDB TABLE_ROWS is an estimate. Compare with the exact counts below.
SELECT TABLE_NAME, ENGINE, TABLE_ROWS AS estimated_rows,
       DATA_LENGTH AS data_bytes, INDEX_LENGTH AS secondary_index_bytes
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('customers', 'customer_addresses')
ORDER BY TABLE_NAME;

-- 5. One row per indexed column. Sequence shows composite index column order.
SELECT TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME,
       NON_UNIQUE, INDEX_TYPE, IS_VISIBLE
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('customers', 'customer_addresses')
ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX;

-- 6. Inspect the declared relationship separately from checking the rows.
SELECT TABLE_NAME, CONSTRAINT_NAME, COLUMN_NAME,
       REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME
FROM information_schema.KEY_COLUMN_USAGE
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'customer_addresses'
  AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY CONSTRAINT_NAME, ORDINAL_POSITION;

-- 7. Count customers separately so customers with two addresses count once.
-- Restrict the returned snapshot to the intended development identity.
SELECT (SELECT COUNT(*) FROM customers) AS customers,
       (SELECT COUNT(*) FROM customer_addresses) AS customer_addresses,
       (SELECT COUNT(DISTINCT customer_id) FROM customer_addresses) AS covered_customers,
       (SELECT COUNT(*)
        FROM customer_addresses AS a
        LEFT JOIN customers AS c ON c.customer_id = a.customer_id
        WHERE c.customer_id IS NULL) AS orphan_addresses
WHERE DATABASE() = 'omnicommerce_crm'
  AND SUBSTRING_INDEX(CURRENT_USER(), '@', 1) = 'crm_user';

COMMIT;
