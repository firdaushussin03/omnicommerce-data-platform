from decimal import Decimal
from time import perf_counter

from sqlalchemy.engine import Engine

from extract_order_item_references import (
    extract_order_item_references,
)
from generate_order_items import generate_order_items
from load_order_items import load_order_items


def seed_order_items(
    engine: Engine,
    batch_size: int = 1000,
    seed: int = 42,
) -> dict[str, int | float | Decimal]:
    """Seed order items using an existing, verified PostgreSQL engine."""

    if type(batch_size) is not int or batch_size <= 0:
        raise ValueError("Batch size must be a positive integer.")

    if type(seed) is not int:
        raise TypeError("Seed must be an integer.")

    workflow_start = perf_counter()

    # 01. Extract the actual stored parent references.
    start = perf_counter()

    orders, products = extract_order_item_references(engine)

    extraction_duration = perf_counter() - start

    # 02. Generate deterministic order items.
    start = perf_counter()

    items = generate_order_items(
        orders=orders,
        products=products,
        seed=seed,
    )

    generation_duration = perf_counter() - start

    # 03. Calculate the expected business totals.
    total_units = sum(item["quantity"] for item in items)

    total_order_value = sum(
        (
            item["quantity"] * item["unit_price"]
            for item in items
        ),
        Decimal("0.00"),
    )

    # 04. Validate, load and reconcile the complete dataset.
    start = perf_counter()

    result = load_order_items(
        engine=engine,
        order_items=items,
        orders=orders,
        products=products,
        batch_size=batch_size,
    )

    loading_duration = perf_counter() - start

    # The loader has committed successfully before returning.
    return {
        "orders": len(orders),
        "products": len(products),
        "generated": len(items),
        "inserted": result["inserted"],
        "skipped": result["skipped"],
        "total_units": total_units,
        "total_order_value": total_order_value,
        "extraction_seconds": extraction_duration,
        "generation_seconds": generation_duration,
        "loading_seconds": loading_duration,
        "workflow_seconds": perf_counter() - workflow_start,
    }