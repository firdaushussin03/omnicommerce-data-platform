-- DBeaver Community | MySQL development CRM | 127.0.0.1:3307
-- Use a fresh SQL editor for crm_user. Execute the identity check first.
-- For the toolbar plan, highlight only SELECT through the semicolon.
-- For actual measurements, highlight EXPLAIN ANALYZE through the semicolon
-- and execute that selection with Ctrl+Enter. Inspect one query at a time.
-- All queries use existing tables. No temporary index is needed.

-- M0. Expect omnicommerce_crm and crm_user@% on the development connection.
SELECT DATABASE() AS database_name, CURRENT_USER() AS account_name,
       VERSION() AS server_version;

-- M1. Address counts. Compare the inner iterator's rows and loops with M2.
-- The address index contains customer_id and the primary key address_id.
EXPLAIN ANALYZE FORMAT=TREE
SELECT c.customer_id, COUNT(a.address_id) AS address_count
FROM omnicommerce_crm.customers AS c
LEFT JOIN omnicommerce_crm.customer_addresses AS a
    ON a.customer_id = c.customer_id
WHERE c.customer_id IN ('CUST00001', 'CUST00002')
GROUP BY c.customer_id
ORDER BY c.customer_id;

-- M2. Same join and customers, plus one expression that needs city.
-- Check whether the address lookup still says "Covering". The customer
-- lookup can remain covered. The output is still one row per customer.
EXPLAIN ANALYZE FORMAT=TREE
SELECT c.customer_id, COUNT(a.address_id) AS address_count,
       MAX(CHAR_LENGTH(a.city)) AS longest_city_name_length
FROM omnicommerce_crm.customers AS c
LEFT JOIN omnicommerce_crm.customer_addresses AS a
    ON a.customer_id = c.customer_id
WHERE c.customer_id IN ('CUST00001', 'CUST00002')
GROUP BY c.customer_id
ORDER BY c.customer_id;

-- M3. Inspect the persistent table after the temporary trial was removed.
-- Compare rows at the scan, filter and aggregate with the Step 3.10.5 log.
EXPLAIN ANALYZE FORMAT=TREE
SELECT COUNT(*) AS selangor_addresses
FROM omnicommerce_crm.customer_addresses
WHERE state = 'Selangor';
