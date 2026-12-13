"""Reconstruction: product generation profile and prefix stability."""
from collections import Counter
from _common import PROJECT_ROOT
from generate_products import generate_products, load_product_candidates
from validate_products import validate_products


def main():
    products = generate_products(product_count=1000, seed=42)
    validate_products(products, expected_count=1000)
    prices = [row['unit_price'] for row in products]
    print(f'Candidate products: {len(load_product_candidates()):,}')
    print(f'Generated products: {len(products):,}')
    print(f'Unique product IDs: {len({row["product_id"] for row in products}):,}')
    print(f'Unique SKUs: {len({row["sku"] for row in products}):,}')
    print(f'Prices: min={min(prices)}, max={max(prices)}, average={sum(prices)/len(prices):.2f}')
    print('Active/inactive:', Counter(row['is_active'] for row in products))
    print('SKU prefixes:', Counter(row['sku'].split('-')[0] for row in products))
    print('Earliest/latest creation:', min(row['created_at'] for row in products), max(row['created_at'] for row in products))
    assert generate_products(product_count=10, seed=42) == products[:10]
    print('PASS: Product generation is prefix-stable.')


if __name__ == '__main__':
    main()
