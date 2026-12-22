-- MySQL 8.4 development CRM. Read-only baseline for the existing tables.
-- Run with crm_user before and after the session-local index experiment.
START TRANSACTION READ ONLY;

SELECT DATABASE() AS database_name, CURRENT_USER() AS account_name,
       VERSION() AS server_version;

-- A. Confirm the two customers' actual address counts and the JOIN plan.
SELECT c.customer_id, COUNT(a.address_id) AS address_count
FROM customers AS c
LEFT JOIN customer_addresses AS a ON a.customer_id = c.customer_id
WHERE c.customer_id IN ('CUST00001', 'CUST00002')
GROUP BY c.customer_id
ORDER BY c.customer_id;

EXPLAIN ANALYZE FORMAT=TREE
SELECT c.customer_id, COUNT(a.address_id) AS address_count
FROM customers AS c
LEFT JOIN customer_addresses AS a ON a.customer_id = c.customer_id
WHERE c.customer_id IN ('CUST00001', 'CUST00002')
GROUP BY c.customer_id
ORDER BY c.customer_id;

-- B. Check the live index definitions and how selective our predicate is.
SELECT INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME, NON_UNIQUE, IS_VISIBLE
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'customer_addresses'
ORDER BY INDEX_NAME, SEQ_IN_INDEX;

SELECT COUNT(*) AS total_addresses,
       COUNT(DISTINCT state) AS distinct_states,
       SUM(state = 'Selangor') AS selangor_addresses,
       ROUND(100.0 * SUM(state = 'Selangor') / NULLIF(COUNT(*), 0), 2) AS pct_matching
FROM customer_addresses;

-- C. Existing exercise 02 used EXPLAIN on this SELECT. Now execute it
-- inside EXPLAIN ANALYZE and inspect actual rows, loops and time.
EXPLAIN ANALYZE FORMAT=TREE
SELECT * FROM customer_addresses WHERE state = 'Selangor';

-- D. Same predicate, different output. One count can be index-covered.
SELECT COUNT(*) AS selangor_count FROM customer_addresses WHERE state = 'Selangor';

EXPLAIN ANALYZE FORMAT=TREE
SELECT COUNT(*) FROM customer_addresses WHERE state = 'Selangor';

COMMIT;
