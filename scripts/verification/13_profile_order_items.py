from collections import Counter
from decimal import Decimal
from time import perf_counter

from _common import development_engine

from extract_order_item_references import (
    extract_order_item_references,
)

from generate_order_items import (
    build_product_weights,
    generate_order_items,
)


SEED = 42

EXPECTED_ORDERS = 100_000
EXPECTED_PRODUCTS = 1_000

MIN_EXPECTED_ITEMS = 200_000
MAX_EXPECTED_ITEMS = 300_000


def main():
    start = perf_counter()

    with development_engine("ecommerce") as engine:
        orders, products = extract_order_item_references(
            engine
        )

    extraction_duration = perf_counter() - start

    if (
        len(orders) != EXPECTED_ORDERS
        or len(products) != EXPECTED_PRODUCTS
    ):
        raise RuntimeError(
            "Unexpected development source population."
        )

    start = perf_counter()

    items = generate_order_items(
        orders=orders,
        products=products,
        seed=SEED,
    )

    generation_duration = perf_counter() - start

    start = perf_counter()

    order_index = {
        order["order_id"]: order
        for order in orders
    }

    product_index = {
        product["product_id"]: product
        for product in products
    }

    item_ids = set()
    order_product_pairs = set()

    items_per_order = Counter()
    quantity_distribution = Counter()
    product_popularity = Counter()

    order_totals = {
        order_id: Decimal("0.00")
        for order_id in order_index
    }

    invalid_items = 0
    total_units = 0

    for item in items:

        item_ids.add(item["order_item_id"])

        order_id = item["order_id"]
        product_id = item["product_id"]

        order_product_pairs.add(
            (order_id, product_id)
        )

        order = order_index.get(order_id)
        product = product_index.get(product_id)

        if (
            order is None
            or product is None
            or not product["is_active"]
            or product["created_at"] > order["order_date"]
            or type(item["quantity"]) is not int
            or not 1 <= item["quantity"] <= 4
            or item["unit_price"] != product["unit_price"]
        ):
            invalid_items += 1
            continue

        quantity = item["quantity"]

        items_per_order[order_id] += 1
        quantity_distribution[quantity] += 1
        product_popularity[product_id] += 1

        total_units += quantity

        order_totals[order_id] += (
            quantity * item["unit_price"]
        )

    missing_orders = (
        set(order_index) - set(items_per_order)
    )

    duplicate_item_ids = len(items) - len(item_ids)

    duplicate_product_lines = (
        len(items) - len(order_product_pairs)
    )

    invalid_item_counts = sum(
        not 1 <= count <= 5
        for count in items_per_order.values()
    )

    item_count_distribution = Counter(
        items_per_order.values()
    )

    total_order_value = sum(
        order_totals.values(),
        Decimal("0.00"),
    )

    average_order_value = (
        total_order_value / len(orders)
    )

    active_product_ids = [
        product["product_id"]
        for product in products
        if product["is_active"]
    ]

    weights = build_product_weights(
        active_product_ids,
        seed=SEED,
    )

    popularity_segments = {
        5: "High popularity",
        2: "Medium popularity",
        1: "Standard popularity",
    }

    segment_products = Counter(weights.values())

    segment_items = Counter()

    for product_id, count in product_popularity.items():
        segment_items[weights[product_id]] += count

    profiling_duration = perf_counter() - start

    # Verify population expansion behaviour.
    prefix = generate_order_items(
        orders=orders[:1000],
        products=products,
        seed=SEED,
    )

    prefix_stable = (
        prefix == items[:len(prefix)]
    )

    print("\nOrder item generation profile")

    print(f"Input orders: {len(orders):,}")
    print(f"Input products: {len(products):,}")
    print(f"Active products: {len(active_product_ids):,}")

    print(f"Generated items: {len(items):,}")
    print(f"Unique item IDs: {len(item_ids):,}")
    print(f"Total purchased units: {total_units:,}")
    print(f"Orders with items: {len(items_per_order):,}")

    print(
        "Products appearing in orders: "
        f"{len(product_popularity):,}"
    )

    print(
        "Average items per order: "
        f"{len(items) / len(orders):.4f}"
    )

    print(
        "Average quantity per item: "
        f"{total_units / len(items):.4f}"
    )

    print("\nItem lines per order")

    for count, frequency in sorted(
        item_count_distribution.items()
    ):
        print(f"{count} items: {frequency:,} orders")

    print("\nQuantity distribution")

    for quantity, frequency in sorted(
        quantity_distribution.items()
    ):
        print(f"Quantity {quantity}: {frequency:,} lines")

    print("\nProduct popularity segments")

    for weight in (5, 2, 1):
        print(
            f"{popularity_segments[weight]}: "
            f"{segment_products[weight]:,} products, "
            f"{segment_items[weight]:,} item lines"
        )

    print("\nTop five products by item lines")

    for product_id, count in sorted(
        product_popularity.items(),
        key=lambda pair: (-pair[1], pair[0]),
    )[:5]:
        print(f"{product_id}: {count:,}")

    print("\nMonetary profile — all order statuses")

    print(
        "Total order value: "
        f"RM {total_order_value:,.2f}"
    )

    print(
        "Average order value: "
        f"RM {average_order_value:,.2f}"
    )

    print(
        "Minimum order value: "
        f"RM {min(order_totals.values()):,.2f}"
    )

    print(
        "Maximum order value: "
        f"RM {max(order_totals.values()):,.2f}"
    )

    print("\nFirst five generated item records")

    for item in items[:5]:
        print(item)

    print("\nFirst order breakdown")

    first_order_id = orders[0]["order_id"]

    for item in items:
        if item["order_id"] == first_order_id:
            line_total = (
                item["quantity"] * item["unit_price"]
            )

            print(
                f"{item['product_id']} | "
                f"quantity={item['quantity']} | "
                f"unit_price={item['unit_price']} | "
                f"line_total={line_total}"
            )

    print(
        f"{first_order_id} total: "
        f"RM {order_totals[first_order_id]:,.2f}"
    )

    print("\nQuality checks")

    print(f"Invalid items: {invalid_items:,}")
    print(f"Duplicate item IDs: {duplicate_item_ids:,}")

    print(
        "Duplicate order-product pairs: "
        f"{duplicate_product_lines:,}"
    )

    print(f"Orders without items: {len(missing_orders):,}")

    print(
        "Orders with invalid item counts: "
        f"{invalid_item_counts:,}"
    )

    print(
        "Prefix stability: "
        f"{'PASS' if prefix_stable else 'FAIL'}"
    )

    print("\nPerformance")

    print(
        "Reference extraction: "
        f"{extraction_duration:.4f} seconds"
    )

    print(
        "Item generation: "
        f"{generation_duration:.4f} seconds"
    )

    print(
        "Item profiling: "
        f"{profiling_duration:.4f} seconds"
    )

    if generation_duration > 0:
        print(
            "Generation throughput: "
            f"{len(items) / generation_duration:,.0f} "
            "items/second"
        )

    if (
        not MIN_EXPECTED_ITEMS <= len(items) <= MAX_EXPECTED_ITEMS
        or invalid_items
        or duplicate_item_ids
        or duplicate_product_lines
        or missing_orders
        or invalid_item_counts
        or not prefix_stable
    ):
        raise RuntimeError(
            "Order item generation verification failed."
        )

    print("\nPASS: Order item generation verified.")
    print("No database records were modified.")


if __name__ == "__main__":
    main()