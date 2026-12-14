from time import perf_counter

from _common import development_engine

from extract_order_item_references import (
    extract_order_item_references,
)


EXPECTED_ORDERS = 100_000
EXPECTED_PRODUCTS = 1_000
EXPECTED_ACTIVE_PRODUCTS = 950


def main():
    start = perf_counter()

    with development_engine("ecommerce") as engine:
        orders, products = extract_order_item_references(
            engine
        )

    duration = perf_counter() - start

    order_ids = {order["order_id"] for order in orders}

    product_ids = {
        product["product_id"]
        for product in products
    }

    active_products = [
        product
        for product in products
        if product["is_active"]
    ]

    inactive_count = len(products) - len(active_products)

    if not active_products:
        raise RuntimeError("No active products available.")

    earliest_order = min(
        order["order_date"]
        for order in orders
    )

    latest_order = max(
        order["order_date"]
        for order in orders
    )

    earliest_active_product = min(
        product["created_at"]
        for product in active_products
    )

    latest_active_product = max(
        product["created_at"]
        for product in active_products
    )

    orders_without_eligible_products = sum(
        order["order_date"] < earliest_active_product
        for order in orders
    )

    orders_after_all_active_products_created = sum(
        order["order_date"] >= latest_active_product
        for order in orders
    )

    print("\nOrder item reference extraction")

    print(f"Extracted orders: {len(orders):,}")
    print(f"Unique order IDs: {len(order_ids):,}")

    print(f"Extracted products: {len(products):,}")
    print(f"Unique product IDs: {len(product_ids):,}")

    print(f"Active products: {len(active_products):,}")
    print(f"Inactive products: {inactive_count:,}")

    print("\nTemporal verification")

    print(f"Earliest order: {earliest_order}")
    print(f"Latest order: {latest_order}")

    print(
        "Earliest active product: "
        f"{earliest_active_product}"
    )

    print(
        "Latest active product: "
        f"{latest_active_product}"
    )

    print(
        "Orders without eligible products: "
        f"{orders_without_eligible_products:,}"
    )

    print(
        "Orders after all active products were created: "
        f"{orders_after_all_active_products_created:,}"
    )

    print("\nFirst three order references")

    for order in orders[:3]:
        print(order)

    print("\nFirst three product references")

    for product in products[:3]:
        print(product)

    print(f"\nExtraction duration: {duration:.4f} seconds")

    if (
        len(orders) != EXPECTED_ORDERS
        or len(order_ids) != EXPECTED_ORDERS
        or len(products) != EXPECTED_PRODUCTS
        or len(product_ids) != EXPECTED_PRODUCTS
        or len(active_products) != EXPECTED_ACTIVE_PRODUCTS
        or orders_without_eligible_products != 0
        or orders_after_all_active_products_created
        != EXPECTED_ORDERS
    ):
        raise RuntimeError(
            "Order item reference verification failed."
        )

    print("PASS: Order reference extraction successful.")
    print("PASS: Product reference extraction successful.")
    print("PASS: Temporal product eligibility verified.")
    print("No database records were modified.")


if __name__ == "__main__":
    main()