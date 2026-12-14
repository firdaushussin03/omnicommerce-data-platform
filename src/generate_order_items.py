import random

from bisect import bisect_right
from itertools import accumulate

from extract_order_item_references import (
    normalize_order_references,
    normalize_product_references,
)


MAX_ORDER_ITEM_COUNT = 999_999

ITEM_COUNTS = (1, 2, 3, 4, 5)
ITEM_COUNT_WEIGHTS = (20, 35, 30, 10, 5)

QUANTITIES = (1, 2, 3, 4)
QUANTITY_WEIGHTS = (70, 20, 8, 2)


def build_product_weights(
    product_ids: list[str],
    seed: int = 42,
) -> dict[str, int]:
    """Assign deterministic purchasing popularity weights."""

    shuffled_ids = sorted(product_ids)

    rng = random.Random(seed + 1)
    rng.shuffle(shuffled_ids)

    high_count = len(shuffled_ids) * 20 // 100
    medium_count = len(shuffled_ids) * 30 // 100

    weights = {}

    for position, product_id in enumerate(shuffled_ids):
        if position < high_count:
            weights[product_id] = 5

        elif position < high_count + medium_count:
            weights[product_id] = 2

        else:
            weights[product_id] = 1

    return weights


def select_distinct_products(
    cumulative_weights: list[int],
    eligible_count: int,
    item_count: int,
    rng: random.Random,
) -> list[int]:
    """Select distinct eligible product positions by weight."""

    if not 1 <= eligible_count <= len(cumulative_weights):
        raise ValueError("Invalid eligible product count.")

    if not 1 <= item_count <= eligible_count:
        raise ValueError("Invalid requested item count.")

    total_weight = cumulative_weights[eligible_count - 1]

    selected_positions = []
    selected_set = set()

    while len(selected_positions) < item_count:

        ticket = rng.randrange(total_weight)

        position = bisect_right(
            cumulative_weights,
            ticket,
            hi=eligible_count,
        )

        if position in selected_set:
            continue

        selected_positions.append(position)
        selected_set.add(position)

    return selected_positions


def generate_order_items(
    orders: list[dict],
    products: list[dict],
    seed: int = 42,
) -> list[dict]:
    """Generate deterministic product lines for stored orders."""

    if type(seed) is not int:
        raise TypeError("Seed must be an integer.")

    if not isinstance(orders, list):
        raise TypeError("Orders must be a list.")

    if not isinstance(products, list):
        raise TypeError("Products must be a list.")

    # Reuse the existing reference validation logic.
    order_references = normalize_order_references(orders)
    product_references = normalize_product_references(products)

    sorted_orders = sorted(
        order_references,
        key=lambda order: order["order_id"],
    )

    # Preserve only products eligible for initial purchases.
    active_products = sorted(
        (
            product
            for product in product_references
            if product["is_active"]
        ),
        key=lambda product: (
            product["created_at"],
            product["product_id"],
        ),
    )

    if not active_products:
        raise ValueError("No active products available.")

    product_ids = [
        product["product_id"]
        for product in active_products
    ]

    product_weights = build_product_weights(
        product_ids,
        seed=seed,
    )

    creation_dates = [
        product["created_at"]
        for product in active_products
    ]

    cumulative_weights = list(accumulate(
        product_weights[product["product_id"]]
        for product in active_products
    ))

    rng = random.Random(seed)
    order_items = []

    for order in sorted_orders:

        # Locate products created by the order timestamp.
        eligible_count = bisect_right(
            creation_dates,
            order["order_date"],
        )

        if eligible_count == 0:
            raise ValueError(
                "No eligible products for order: "
                f"{order['order_id']}"
            )

        requested_count = rng.choices(
            ITEM_COUNTS,
            weights=ITEM_COUNT_WEIGHTS,
            k=1,
        )[0]

        # Small catalogs may not contain enough distinct products.
        item_count = min(
            requested_count,
            eligible_count,
        )

        selected_positions = select_distinct_products(
            cumulative_weights=cumulative_weights,
            eligible_count=eligible_count,
            item_count=item_count,
            rng=rng,
        )

        if len(order_items) + item_count > MAX_ORDER_ITEM_COUNT:
            raise ValueError(
                "Maximum order item population exceeded."
            )

        for position in selected_positions:

            product = active_products[position]

            quantity = rng.choices(
                QUANTITIES,
                weights=QUANTITY_WEIGHTS,
                k=1,
            )[0]

            item_number = len(order_items) + 1

            order_items.append({
                "order_item_id": f"OIT{item_number:06d}",
                "order_id": order["order_id"],
                "product_id": product["product_id"],
                "quantity": quantity,
                "unit_price": product["unit_price"],
            })

    return order_items