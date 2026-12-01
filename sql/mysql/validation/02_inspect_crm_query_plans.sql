-- =====================================================
-- OmniCommerce CRM Query Optimization Exercises
--
-- Purpose:
-- Inspect existing indexes and compare access methods.
--
-- No indexes or database records are modified.
-- EXPLAIN ANALYZE executes the associated SELECT query.
-- =====================================================


-- 01. Inspect existing indexes.

SHOW INDEX FROM customers;

SHOW INDEX FROM customer_addresses;


-- 02. Primary key lookup.
-- Expected access type: const

EXPLAIN
SELECT *
FROM customer_addresses
WHERE address_id = 'ADDR00001';


-- 03. Secondary index lookup.
-- Expected access type: ref

EXPLAIN
SELECT
    address_id,
    city,
    state,
    postcode
FROM customer_addresses
WHERE customer_id = 'CUST00001';


-- 04. Full table scan using an index hint.
-- Expected access type: ALL

EXPLAIN
SELECT
    address_id,
    city,
    state,
    postcode
FROM customer_addresses
IGNORE INDEX (fk_addresses_customer)
WHERE customer_id = 'CUST00001';


-- 05. Measure indexed execution.

EXPLAIN ANALYZE
SELECT
    address_id,
    city,
    state,
    postcode
FROM customer_addresses
WHERE customer_id = 'CUST00001';


-- 06. Measure full table scan execution.

EXPLAIN ANALYZE
SELECT
    address_id,
    city,
    state,
    postcode
FROM customer_addresses
IGNORE INDEX (fk_addresses_customer)
WHERE customer_id = 'CUST00001';


-- 07. Covering index lookup.
-- Expected Extra: Using index

EXPLAIN
SELECT
    customer_id,
    address_id
FROM customer_addresses
WHERE customer_id = 'CUST00001';


-- 08. Filter on an unindexed column.
-- Expected access type: ALL

EXPLAIN
SELECT *
FROM customer_addresses
WHERE state = 'Selangor';