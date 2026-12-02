-- =====================================================
-- OmniCommerce Product Catalogue Verification
--
-- Database: omnicommerce_ecommerce
-- Expected products: 1,000
-- Expected active products: 950
-- Expected inactive products: 50
--
-- All queries are read-only.
-- =====================================================

BEGIN READ ONLY;


-- 01. Verify database identity.

SELECT
    current_database() AS database_name,
    current_user AS database_user;


-- 02. Verify record counts and uniqueness.

SELECT
    COUNT(*) AS total_products,

    COUNT(DISTINCT product_id) AS unique_product_ids,
    COUNT(DISTINCT sku) AS unique_skus,
    COUNT(DISTINCT product_name) AS unique_product_names,

    COUNT(*) - COUNT(DISTINCT product_id)
        AS duplicate_product_ids,

    COUNT(*) - COUNT(DISTINCT sku)
        AS duplicate_skus

FROM public.products;


-- 03. Verify data completeness.

SELECT
    COUNT(*) AS invalid_product_records
FROM public.products
WHERE product_id IS NULL
   OR TRIM(product_id) = ''
   OR sku IS NULL
   OR TRIM(sku) = ''
   OR product_name IS NULL
   OR TRIM(product_name) = ''
   OR unit_price IS NULL
   OR is_active IS NULL
   OR created_at IS NULL
   OR updated_at IS NULL;


-- 04. Verify product ID and SKU formats.

SELECT
    COUNT(*) FILTER (
        WHERE product_id !~ '^PROD[0-9]{5}$'
    ) AS invalid_product_ids,

    COUNT(*) FILTER (
        WHERE sku !~ '^[A-Z]{1,10}-[0-9]{5}$'
    ) AS invalid_skus

FROM public.products;


-- 05. Verify monetary values.

SELECT
    MIN(unit_price) AS minimum_price,
    MAX(unit_price) AS maximum_price,
    ROUND(AVG(unit_price), 2) AS average_price,

    COUNT(*) FILTER (
        WHERE unit_price NOT BETWEEN
            0.01 AND 9999999999.99
    ) AS invalid_prices,

    COUNT(*) FILTER (
        WHERE SCALE(unit_price) <> 2
    ) AS invalid_price_scale

FROM public.products;


-- 06. Verify product activation status.

SELECT
    COUNT(*) AS total_products,

    COUNT(*) FILTER (
        WHERE is_active
    ) AS active_products,

    COUNT(*) FILTER (
        WHERE NOT is_active
    ) AS inactive_products,

    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_active)
        / NULLIF(COUNT(*), 0),
        2
    ) AS active_percentage

FROM public.products;


-- 07. Verify timestamp consistency.

SELECT
    MIN(created_at) AS earliest_creation,
    MAX(created_at) AS latest_creation,

    COUNT(*) FILTER (
        WHERE NOT isfinite(created_at)
           OR NOT isfinite(updated_at)
    ) AS invalid_timestamps,

    COUNT(*) FILTER (
        WHERE updated_at < created_at
    ) AS invalid_timestamp_sequence,

    COUNT(*) FILTER (
        WHERE updated_at <> created_at
    ) AS modified_products,

    COUNT(*) FILTER (
        WHERE created_at < TIMESTAMPTZ '2025-01-01 00:00:00+00'
           OR created_at >= TIMESTAMPTZ '2026-01-01 00:00:00+00'
    ) AS outside_catalog_date_range

FROM public.products;


-- 08. Detect duplicate normalized product names.

SELECT
    LOWER(TRIM(product_name)) AS normalized_name,
    COUNT(*) AS duplicate_count

FROM public.products

GROUP BY LOWER(TRIM(product_name))

HAVING COUNT(*) > 1;


-- 09. Analyse product category distribution.

SELECT
    SPLIT_PART(sku, '-', 1) AS sku_prefix,

    COUNT(*) AS total_products,

    COUNT(*) FILTER (
        WHERE is_active
    ) AS active_products,

    COUNT(*) FILTER (
        WHERE NOT is_active
    ) AS inactive_products,

    MIN(unit_price) AS minimum_price,
    MAX(unit_price) AS maximum_price,
    ROUND(AVG(unit_price), 2) AS average_price,

    ROUND(
        100.0 * COUNT(*) /
        SUM(COUNT(*)) OVER (),
        2
    ) AS product_percentage

FROM public.products

GROUP BY SPLIT_PART(sku, '-', 1)

ORDER BY sku_prefix;


-- 10. Inspect sample product records.

SELECT
    product_id,
    sku,
    product_name,
    unit_price,
    is_active,
    created_at,
    updated_at

FROM public.products

ORDER BY product_id

LIMIT 5;


COMMIT;