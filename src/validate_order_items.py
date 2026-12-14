import re
from collections import Counter
from decimal import Decimal

from extract_order_item_references import (
    CENT,
    MAX_UNIT_PRICE,
    ORDER_ID_PATTERN,
    PRODUCT_ID_PATTERN,
    normalize_order_references,
    normalize_product_references,
)

from generate_order_items import (
    ITEM_COUNTS,
    QUANTITIES,
    MAX_ORDER_ITEM_COUNT,
)


ORDER_ITEM_ID_PATTERN = re.compile(r"OIT[0-9]{6}")

REQUIRED_FIELDS = {
    "order_item_id",
    "order_id",
    "product_id",
    "quantity",
    "unit_price",
}


def validate_order_items(
    order_items: list[dict],
    orders: list[dict],
    products: list[dict],
    expected_count: int,
) -> None:
    """Validate a complete initial synthetic order item dataset."""

    if not isinstance(order_items, list):
        raise TypeError("Order items must be a list.")

    if not isinstance(orders, list):
        raise TypeError("Orders must be a list.")

    if not isinstance(products, list):
        raise TypeError("Products must be a list.")

    if (
        type(expected_count) is not int
        or not 1 <= expected_count <= MAX_ORDER_ITEM_COUNT
    ):
        raise ValueError("Invalid expected order item count.")

    if len(order_items) != expected_count:
        raise ValueError(
            f"Expected {expected_count} order items, "
            f"received {len(order_items)}."
        )

    # Validate parent reference datasets.

    order_index = {
        order["order_id"]: order
        for order in normalize_order_references(orders)
    }

    product_index = {
        product["product_id"]: product
        for product in normalize_product_references(products)
    }

    seen_item_ids = set()
    seen_order_product_pairs = set()
    items_per_order = Counter()

    # Validate each individual item.

    for position, item in enumerate(order_items, start=1):

        if not isinstance(item, dict):
            raise TypeError(
                f"Order item at position {position} "
                "must be a dictionary."
            )

        if set(item) != REQUIRED_FIELDS:
            raise ValueError(
                f"Invalid fields at item position {position}."
            )

        order_item_id = item["order_item_id"]
        order_id = item["order_id"]
        product_id = item["product_id"]
        quantity = item["quantity"]
        unit_price = item["unit_price"]

        # 01. Validate the item identifier.

        if (
            not isinstance(order_item_id, str)
            or not ORDER_ITEM_ID_PATTERN.fullmatch(order_item_id)
            or order_item_id == "OIT000000"
        ):
            raise ValueError(
                f"Invalid order item ID: {order_item_id}"
            )

        if order_item_id in seen_item_ids:
            raise ValueError(
                f"Duplicate order item ID: {order_item_id}"
            )

        # 02. Validate the order reference.

        if (
            not isinstance(order_id, str)
            or not ORDER_ID_PATTERN.fullmatch(order_id)
            or order_id == "ORD000000"
        ):
            raise ValueError(f"Invalid order ID: {order_id}")

        if order_id not in order_index:
            raise ValueError(f"Unknown order ID: {order_id}")

        # 03. Validate the product reference.

        if (
            not isinstance(product_id, str)
            or not PRODUCT_ID_PATTERN.fullmatch(product_id)
        ):
            raise ValueError(
                f"Invalid product ID: {product_id}"
            )

        if product_id not in product_index:
            raise ValueError(
                f"Unknown product ID: {product_id}"
            )

        order = order_index[order_id]
        product = product_index[product_id]

        # 04. Validate purchasing eligibility.

        if not product["is_active"]:
            raise ValueError(
                f"Inactive product: {product_id}"
            )

        if product["created_at"] > order["order_date"]:
            raise ValueError(
                "Product created after order date: "
                f"{order_item_id}"
            )

        # 05. Validate quantity.

        if (
            type(quantity) is not int
            or quantity not in QUANTITIES
        ):
            raise ValueError(
                f"Invalid quantity: {order_item_id}"
            )

        # 06. Validate monetary precision and value.

        if (
            not isinstance(unit_price, Decimal)
            or not unit_price.is_finite()
            or unit_price < 0
            or unit_price > MAX_UNIT_PRICE
            or unit_price != unit_price.quantize(CENT)
        ):
            raise ValueError(
                f"Invalid unit price: {order_item_id}"
            )

        if unit_price != product["unit_price"]:
            raise ValueError(
                "Transaction price does not match "
                f"initial catalog price: {order_item_id}"
            )

        # 07. Reject duplicate products within an order.

        order_product_pair = (order_id, product_id)

        if order_product_pair in seen_order_product_pairs:
            raise ValueError(
                "Duplicate order-product pair: "
                f"{order_id}, {product_id}"
            )

        seen_item_ids.add(order_item_id)

        seen_order_product_pairs.add(
            order_product_pair
        )

        items_per_order[order_id] += 1

        # 08. Enforce maximum item lines per order.

        if items_per_order[order_id] > max(ITEM_COUNTS):
            raise ValueError(
                f"Too many item lines for order: {order_id}"
            )

    # 09. Verify that every supplied order has items.

    missing_orders = set(order_index) - set(items_per_order)

    if missing_orders:
        raise ValueError(
            "Orders without items: "
            f"{sorted(missing_orders)[:5]}"
        )

    print(f"PASS: Validated {len(order_items):,} order items.")