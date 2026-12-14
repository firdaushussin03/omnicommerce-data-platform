from decimal import Decimal
from time import perf_counter

from sqlalchemy import text

from _common import development_engine

from extract_order_item_references import (
    SELECT_ORDER_REFERENCES,
    SELECT_PRODUCT_REFERENCES,
    normalize_order_references,
    normalize_product_references,
)
from generate_order_items import generate_order_items
from validate_order_items import validate_order_items


SEED = 42

EXPECTED_ORDERS = 100_000
EXPECTED_PRODUCTS = 1_000
EXPECTED_ITEMS = 245_070
EXPECTED_UNITS = 347_701
EXPECTED_VALUE = Decimal("43510455.90")


SELECT_STORED_ITEMS = text("""
    SELECT
        order_item_id,
        order_id,
        product_id,
        quantity,
        unit_price
    FROM public.order_items
    ORDER BY order_item_id
""")


SELECT_ORDER_TOTALS = text("""
    SELECT
        order_id,
        COUNT(*) AS item_count,
        SUM(quantity) AS total_units,
        SUM(quantity * unit_price) AS total_value
    FROM public.order_items
    GROUP BY order_id
""")


def calculate_order_totals(
    items: list[dict],
) -> dict[str, dict]:
    """Calculate independent Python totals for each order."""

    totals = {}

    for item in items:
        order_id = item["order_id"]

        if order_id not in totals:
            totals[order_id] = {
                "item_count": 0,
                "total_units": 0,
                "total_value": Decimal("0.00"),
            }

        totals[order_id]["item_count"] += 1

        totals[order_id]["total_units"] += (
            item["quantity"]
        )

        totals[order_id]["total_value"] += (
            item["quantity"] * item["unit_price"]
        )

    return totals


def main():
    start = perf_counter()

    # Read all references, items and SQL totals
    # from one consistent PostgreSQL snapshot.

    with development_engine("ecommerce") as engine:

        with engine.begin() as connection:

            connection.execute(text("""
                SET TRANSACTION
                    ISOLATION LEVEL REPEATABLE READ,
                    READ ONLY
            """))

            connection.execute(
                text("SET LOCAL TIME ZONE 'UTC'")
            )

            orders = normalize_order_references(
                connection.execute(
                    SELECT_ORDER_REFERENCES
                ).mappings()
            )

            products = normalize_product_references(
                connection.execute(
                    SELECT_PRODUCT_REFERENCES
                ).mappings()
            )

            stored_items = [
                dict(row)
                for row in connection.execute(
                    SELECT_STORED_ITEMS
                ).mappings()
            ]

            stored_order_totals = {
                row["order_id"]: {
                    "item_count": row["item_count"],
                    "total_units": row["total_units"],
                    "total_value": row["total_value"],
                }
                for row in connection.execute(
                    SELECT_ORDER_TOTALS
                ).mappings()
            }

    # Regenerate the expected initial snapshot.

    expected_items = generate_order_items(
        orders=orders,
        products=products,
        seed=SEED,
    )

    expected_index = {
        item["order_item_id"]: item
        for item in expected_items
    }

    stored_index = {
        item["order_item_id"]: item
        for item in stored_items
    }

    # 01. Full-field reconciliation.

    missing_ids = set(expected_index) - set(stored_index)

    unexpected_ids = set(stored_index) - set(expected_index)

    mismatched_ids = {
        item_id
        for item_id in expected_index.keys() & stored_index.keys()
        if expected_index[item_id] != stored_index[item_id]
    }

    duplicate_ids = len(stored_items) - len(stored_index)

    # 02. Order-level financial reconciliation.

    expected_order_totals = calculate_order_totals(
        expected_items
    )

    missing_orders = (
        set(expected_order_totals)
        - set(stored_order_totals)
    )

    unexpected_orders = (
        set(stored_order_totals)
        - set(expected_order_totals)
    )

    mismatched_orders = {
        order_id
        for order_id in (
            expected_order_totals.keys()
            & stored_order_totals.keys()
        )
        if (
            expected_order_totals[order_id]
            != stored_order_totals[order_id]
        )
    }

    # 03. Dataset-level reconciliation.

    expected_units = sum(
        item["quantity"]
        for item in expected_items
    )

    stored_units = sum(
        order["total_units"]
        for order in stored_order_totals.values()
    )

    expected_value = sum(
        (
            item["quantity"] * item["unit_price"]
            for item in expected_items
        ),
        Decimal("0.00"),
    )

    stored_value = sum(
        (
            order["total_value"]
            for order in stored_order_totals.values()
        ),
        Decimal("0.00"),
    )

    print("\nFull-field order item reconciliation")

    print(f"Parent orders: {len(orders):,}")
    print(f"Parent products: {len(products):,}")

    print(f"Expected items: {len(expected_items):,}")
    print(f"Stored items: {len(stored_items):,}")

    print(f"Missing item IDs: {len(missing_ids):,}")
    print(f"Unexpected item IDs: {len(unexpected_ids):,}")
    print(f"Mismatched item records: {len(mismatched_ids):,}")
    print(f"Duplicate stored IDs: {duplicate_ids:,}")

    print("\nOrder-level reconciliation")

    print(f"Expected orders: {len(expected_order_totals):,}")
    print(f"Stored orders: {len(stored_order_totals):,}")

    print(f"Missing orders: {len(missing_orders):,}")
    print(f"Unexpected orders: {len(unexpected_orders):,}")
    print(f"Mismatched order totals: {len(mismatched_orders):,}")

    print("\nDataset-level reconciliation")

    print(f"Expected units: {expected_units:,}")
    print(f"Stored units: {stored_units:,}")

    print(f"Expected value: RM {expected_value:,.2f}")
    print(f"Stored value: RM {stored_value:,.2f}")

    print(
        f"Monetary difference: "
        f"RM {stored_value - expected_value:,.2f}"
    )

    if (
        missing_ids
        or unexpected_ids
        or mismatched_ids
        or duplicate_ids
        or missing_orders
        or unexpected_orders
        or mismatched_orders
        or len(orders) != EXPECTED_ORDERS
        or len(products) != EXPECTED_PRODUCTS
        or len(expected_items) != EXPECTED_ITEMS
        or len(stored_items) != EXPECTED_ITEMS
        or expected_units != EXPECTED_UNITS
        or stored_units != EXPECTED_UNITS
        or expected_value != EXPECTED_VALUE
        or stored_value != EXPECTED_VALUE
    ):
        print("\nMismatch samples")

        print(f"Missing items: {sorted(missing_ids)[:5]}")
        print(f"Unexpected items: {sorted(unexpected_ids)[:5]}")
        print(f"Mismatched items: {sorted(mismatched_ids)[:5]}")
        print(f"Mismatched orders: {sorted(mismatched_orders)[:5]}")

        raise RuntimeError(
            "Order item reconciliation failed."
        )

    # 04. Validate the actual stored dataset.

    validate_order_items(
        order_items=stored_items,
        orders=orders,
        products=products,
        expected_count=EXPECTED_ITEMS,
    )

    print("\nFirst order reconciliation")

    first_order_id = min(expected_order_totals)

    print(f"Order ID: {first_order_id}")

    print(
        f"Expected: {expected_order_totals[first_order_id]}"
    )

    print(
        f"Stored: {stored_order_totals[first_order_id]}"
    )

    duration = perf_counter() - start

    print(f"\nReconciliation duration: {duration:.4f} seconds")

    print("PASS: Full-field item reconciliation.")
    print("PASS: Order-level financial reconciliation.")
    print("PASS: Dataset-level financial reconciliation.")
    print("PASS: Stored order item validation.")
    print("No database records were modified.")


if __name__ == "__main__":
    main()