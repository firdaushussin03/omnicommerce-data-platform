-- MySQL 8.4, development crm_db only. Run before and after 05 as a local
-- administrator with sys selected. Keep the observer out of the CRM digest set.
-- No grants, counter resets, customer values or query samples.
-- Monitoring counters are live, even in a read-only transaction.
START TRANSACTION READ ONLY;

-- 1. Verify the observer connection and server configuration.
SELECT DATABASE() AS observer_db, CURRENT_USER() AS observer_account,
       VERSION() AS server_version, UTC_TIMESTAMP() AS observed_utc,
       @@performance_schema AS performance_schema_enabled,
       EXISTS (SELECT 1 FROM information_schema.SCHEMATA
               WHERE SCHEMA_NAME = 'omnicommerce_crm') AS crm_visible;

SHOW GLOBAL STATUS WHERE Variable_name IN ('Uptime', 'Performance_schema_digest_lost');

-- 2. Compare the same five objects with the earlier crm_user metadata check.
SELECT TABLE_SCHEMA, TABLE_NAME
FROM information_schema.TABLES
WHERE (TABLE_SCHEMA = 'performance_schema' AND TABLE_NAME IN (
           'setup_consumers', 'events_statements_summary_by_digest',
           'table_io_waits_summary_by_index_usage'))
   OR (TABLE_SCHEMA = 'sys' AND TABLE_NAME IN (
           'statement_analysis', 'schema_index_statistics'))
ORDER BY TABLE_SCHEMA, TABLE_NAME;

-- 3. Check collection switches and the instruments for SELECT and table I/O.
SELECT NAME, ENABLED
FROM performance_schema.setup_consumers
WHERE NAME IN ('global_instrumentation', 'thread_instrumentation',
               'events_statements_current', 'statements_digest')
ORDER BY NAME;

SELECT NAME, ENABLED, TIMED
FROM performance_schema.setup_instruments
WHERE NAME IN ('statement/sql/select', 'wait/io/table/sql/handler')
ORDER BY NAME;

-- 4. Compare this ONE row across runs. A unique column alias identifies 05.
-- Empty history gives zero totals. The first successful run should add
-- three calls and six rows sent. Other concurrent clients may also contribute.
SELECT COUNT(*) AS probe_groups,
       COALESCE(SUM(COUNT_STAR), 0) AS probe_calls,
       COALESCE(SUM(SUM_ROWS_SENT), 0) AS probe_rows_sent,
       COALESCE(SUM(SUM_ROWS_EXAMINED), 0) AS probe_rows_examined,
       ROUND(COALESCE(SUM(SUM_TIMER_WAIT), 0) / 1000000000.0, 4) AS probe_total_ms
FROM performance_schema.events_statements_summary_by_digest
WHERE SCHEMA_NAME = 'omnicommerce_crm' AND DIGEST IS NOT NULL
  AND LOCATE('oc_probe_addresses', LOWER(DIGEST_TEXT)) > 0;

-- 5. Top CRM statements by cumulative time. Use numeric picoseconds for
-- sorting. The digest prefix is for display only. This is a schema filter,
-- so it covers all accounts using omnicommerce_crm as their default database.
SELECT LEFT(DIGEST, 16) AS digest_prefix, COUNT_STAR AS calls,
       ROUND(SUM_TIMER_WAIT / 1000000000.0, 3) AS total_ms,
       ROUND(AVG_TIMER_WAIT / 1000000000.0, 3) AS mean_ms,
       SUM_ROWS_EXAMINED AS examined, SUM_ROWS_SENT AS sent,
       SUM_CREATED_TMP_DISK_TABLES AS disk_tmp_tables,
       SUM_NO_INDEX_USED AS no_index_events
FROM performance_schema.events_statements_summary_by_digest
WHERE SCHEMA_NAME = 'omnicommerce_crm' AND DIGEST IS NOT NULL
ORDER BY SUM_TIMER_WAIT DESC, DIGEST
LIMIT 8;

-- 6. The sys view formats durations for people. Join on the full digest
-- and schema to preserve numeric ordering without printing any SQL text.
SELECT LEFT(s.digest, 16) AS digest_prefix, s.exec_count,
       s.total_latency, s.avg_latency, s.rows_examined, s.rows_sent
FROM sys.statement_analysis AS s
JOIN performance_schema.events_statements_summary_by_digest AS d
  ON d.SCHEMA_NAME = s.db AND d.DIGEST = s.digest
WHERE d.SCHEMA_NAME = 'omnicommerce_crm'
ORDER BY d.SUM_TIMER_WAIT DESC, d.DIGEST
LIMIT 8;

-- 7. Table I/O counters. NULL index names also include inserts.
SELECT OBJECT_NAME AS table_name, COALESCE(INDEX_NAME, '(none)') AS index_name,
       COUNT_FETCH, COUNT_INSERT, COUNT_UPDATE, COUNT_DELETE
FROM performance_schema.table_io_waits_summary_by_index_usage
WHERE OBJECT_SCHEMA = 'omnicommerce_crm'
  AND OBJECT_NAME IN ('customers', 'customer_addresses')
ORDER BY OBJECT_NAME, INDEX_NAME;

-- 8. Compare named index activity with the sys summary.
SELECT table_name, index_name, rows_selected, select_latency
FROM sys.schema_index_statistics
WHERE table_schema = 'omnicommerce_crm'
  AND table_name IN ('customers', 'customer_addresses')
ORDER BY table_name, index_name;

COMMIT;
