
-- Start a database transaction.
BEGIN;

-- Insert one valid test product.
INSERT INTO public.products (
    product_id,
    sku,
    product_name,
    unit_price
)
VALUES (
    'PTEST001',
    'KB-TEST-001',
    'Mechanical Keyboard',
    159.90
);

-- Verify the product exists inside this transaction.
SELECT
    product_id,
    sku,
    product_name,
    unit_price,
    is_active
FROM public.products
WHERE product_id = 'PTEST001';

-- Undo our test insertion.
ROLLBACK;
