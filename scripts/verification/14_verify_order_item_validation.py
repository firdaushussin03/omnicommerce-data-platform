from decimal import Decimal
from time import perf_counter

from _common import development_engine

from extract_order_item_references import (
    extract_order_item_references,
)

from generate_order_items import generate_order_items
from validate_order_items import validate_order_items


SEED = 42

EXPECTED_ORDERS = 100_000
EXPECTED_PRODUCTS = 1_000
EXPECTED_ITEMS = 245_070
EXPECTED_UNITS = 347_701

EXPECTED_ORDER_VALUE = Decimal("43510455.90")


def main():

    workflow_start = perf_counter()

    # 01. Extract stored parent references.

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

    # 02. Generate order items.

    start = perf_counter()

    items = generate_order_items(
        orders=orders,
        products=products,
        seed=SEED,
    )

    generation_duration = perf_counter() - start

    # 03. Independently validate the generated dataset.

    start = perf_counter()

    validate_order_items(
        order_items=items,
        orders=orders,
        products=products,
        expected_count=EXPECTED_ITEMS,
    )

    validation_duration = perf_counter() - start

    # 04. Verify known snapshot totals.

    total_units = sum(
        item["quantity"]
        for item in items
    )

    total_order_value = sum(
        (
            item["quantity"] * item["unit_price"]
            for item in items
        ),
        Decimal("0.00"),
    )

    if total_units != EXPECTED_UNITS:
        raise RuntimeError(
            "Generated quantity total has changed."
        )

    if total_order_value != EXPECTED_ORDER_VALUE:
        raise RuntimeError(
            "Generated monetary total has changed."
        )

    workflow_duration = perf_counter() - workflow_start

    measured_duration = (
        extraction_duration
        + generation_duration
        + validation_duration
    )

    print("\nFull-scale order item validation")

    print(f"Extracted orders: {len(orders):,}")
    print(f"Extracted products: {len(products):,}")
    print(f"Generated items: {len(items):,}")
    print(f"Validated items: {len(items):,}")
    print(f"Total purchased units: {total_units:,}")

    print(
        f"Total order value: "
        f"RM {total_order_value:,.2f}"
    )

    print("\nPerformance summary")

    print(
        f"Reference extraction: "
        f"{extraction_duration:.4f} seconds"
    )

    print(
        f"Item generation: "
        f"{generation_duration:.4f} seconds"
    )

    print(
        f"Item validation: "
        f"{validation_duration:.4f} seconds"
    )

    print(
        f"Total measured stages: "
        f"{measured_duration:.4f} seconds"
    )

    print(
        f"Workflow duration: "
        f"{workflow_duration:.4f} seconds"
    )

    if validation_duration > 0:
        print(
            "Validation throughput: "
            f"{len(items) / validation_duration:,.0f} "
            "items/second"
        )

    print("\nPASS: Full-scale order item validation.")
    print("PASS: Quantity reconciliation.")
    print("PASS: Monetary reconciliation.")
    print("No database records were modified.")


if __name__ == "__main__":
    main()