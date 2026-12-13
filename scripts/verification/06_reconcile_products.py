"""Reconstruction of the Phase 3.6 full-product reconciliation."""
from _common import development_engine, read_rows, reconcile
from generate_products import generate_products
from validate_products import validate_products


def main():
    expected = generate_products(product_count=1000, seed=42)
    validate_products(expected, expected_count=1000)
    with development_engine('ecommerce') as engine:
        stored = read_rows(engine, '''SELECT product_id, sku, product_name, unit_price,
            is_active, created_at, updated_at FROM public.products ORDER BY product_id''')
    reconcile(expected, stored, 'product_id', 'products')


if __name__ == '__main__':
    main()
