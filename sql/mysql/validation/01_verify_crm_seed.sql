-- =====================================================
-- OmniCommerce CRM Source Data Verification
-- Database: omnicommerce_crm
--
-- Purpose:
-- Verify synthetic CRM data after database seeding.
--
-- Expected full-scale population:
-- Customers: 10,000
-- Customer addresses: 12,000
--
-- All queries in this script are read-only.
-- =====================================================


-- 01. Verify database identity.

SELECT DATABASE() AS database_name;


-- 02. Verify record counts.

SELECT
    'customers' AS table_name,
    COUNT(*) AS total_records
FROM customers

UNION ALL

SELECT
    'customer_addresses',
    COUNT(*)
FROM customer_addresses;


-- 03. Verify customer uniqueness.

SELECT
    COUNT(*) AS total_customers,
    COUNT(DISTINCT customer_id) AS unique_customer_ids,
    COUNT(DISTINCT email) AS unique_emails,
    COUNT(*) - COUNT(DISTINCT customer_id)
        AS duplicate_customer_ids,
    COUNT(*) - COUNT(DISTINCT email)
        AS duplicate_emails
FROM customers;


-- 04. Verify address uniqueness.

SELECT
    COUNT(*) AS total_addresses,
    COUNT(DISTINCT address_id) AS unique_address_ids,
    COUNT(*) - COUNT(DISTINCT address_id)
        AS duplicate_address_ids,
    COUNT(DISTINCT customer_id) AS unique_customers
FROM customer_addresses;


-- 05. Verify customer completeness.

SELECT
    COUNT(*) AS invalid_customer_records
FROM customers
WHERE customer_id IS NULL
   OR TRIM(customer_id) = ''
   OR full_name IS NULL
   OR TRIM(full_name) = ''
   OR email IS NULL
   OR TRIM(email) = ''
   OR created_at IS NULL;


-- 06. Verify address completeness.

SELECT
    COUNT(*) AS invalid_address_records
FROM customer_addresses
WHERE address_id IS NULL
   OR TRIM(address_id) = ''
   OR customer_id IS NULL
   OR TRIM(customer_id) = ''
   OR city IS NULL
   OR TRIM(city) = ''
   OR state IS NULL
   OR TRIM(state) = ''
   OR postcode IS NULL
   OR TRIM(postcode) = '';


-- 07. Detect orphan addresses.

SELECT
    COUNT(*) AS orphan_addresses
FROM customer_addresses AS a
LEFT JOIN customers AS c
    ON a.customer_id = c.customer_id
WHERE c.customer_id IS NULL;


-- 08. Detect customers without addresses.

SELECT
    COUNT(*) AS customers_without_addresses
FROM customers AS c
LEFT JOIN customer_addresses AS a
    ON c.customer_id = a.customer_id
WHERE a.address_id IS NULL;


-- 09. Verify customer address distribution.

WITH customer_address_counts AS (
    SELECT
        c.customer_id,
        COUNT(a.address_id) AS address_count
    FROM customers AS c
    LEFT JOIN customer_addresses AS a
        ON c.customer_id = a.customer_id
    GROUP BY c.customer_id
)

SELECT
    address_count,
    COUNT(*) AS customer_count
FROM customer_address_counts
GROUP BY address_count
ORDER BY address_count;


-- 10. Verify postcode format.

SELECT
    COUNT(*) AS invalid_postcodes
FROM customer_addresses
WHERE postcode IS NULL
   OR CHAR_LENGTH(postcode) <> 5
   OR NOT REGEXP_LIKE(postcode, '^[0-9]{5}$');


-- 11. Verify leading-zero postcode preservation.

SELECT
    address_id,
    customer_id,
    city,
    state,
    postcode
FROM customer_addresses
WHERE postcode LIKE '0%'
ORDER BY address_id
LIMIT 10;


-- 12. Detect duplicate customer locations.

SELECT
    customer_id,
    city,
    state,
    postcode,
    COUNT(*) AS duplicate_count
FROM customer_addresses
GROUP BY
    customer_id,
    city,
    state,
    postcode
HAVING COUNT(*) > 1;


-- 13. Analyse geographical distribution.

SELECT
    state,
    COUNT(*) AS total_addresses,
    COUNT(DISTINCT customer_id) AS unique_customers,
    ROUND(
        100.0 * COUNT(*) /
        SUM(COUNT(*)) OVER (),
        2
    ) AS address_percentage
FROM customer_addresses
GROUP BY state
ORDER BY total_addresses DESC;

-- 14. Verify historical customer registration dates.

SELECT
    COUNT(*) AS total_customers,
    MIN(created_at) AS earliest_registration,
    MAX(created_at) AS latest_registration,
    COUNT(DISTINCT created_at) AS unique_timestamps,
    COUNT(
        DISTINCT DATE_FORMAT(created_at, '%Y-%m')
    ) AS registration_months
FROM customers;


-- 15. Detect invalid registration timestamps.
-- MySQL DATETIME values represent UTC.

SELECT
    COUNT(*) AS invalid_registration_timestamps
FROM customers
WHERE created_at IS NULL
   OR created_at < '2024-01-01 00:00:00'
   OR created_at >= '2026-11-01 00:00:00';


-- 16. Analyse monthly customer registrations.

SELECT
    DATE_FORMAT(created_at, '%Y-%m')
        AS registration_month,
    COUNT(*) AS customer_count
FROM customers
GROUP BY registration_month
ORDER BY registration_month;