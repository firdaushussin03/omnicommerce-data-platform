from decimal import Decimal

import pytest
from sqlalchemy import text

from extract_customers import extract_customers
from extract_order_item_references import (
    extract_order_item_references,
)
from generate_customers import generate_customers
from generate_products import generate_products
from generate_orders import generate_orders
from generate_order_items import generate_order_items
from load_customers import load_customers
from load_products import load_products
from load_orders import load_orders
from seed_order_items import seed_order_items


SEED = 42
CUSTOMER_COUNT = 20
PRODUCT_COUNT = 10
ORDER_COUNT = 20


@pytest.fixture
def seeded_parents(clean_engine, clean_postgres_engine):
    """Prepare both source databases for the order item workflow."""

    customers = generate_customers(CUSTOMER_COUNT)

    load_customers(
        clean_engine,
        customers,
        batch_size=10,
    )

    customer_references = extract_customers(clean_engine)

    products = generate_products(
        PRODUCT_COUNT,
        seed=SEED,
    )

    load_products(
        clean_postgres_engine,
        products,
        batch_size=5,
    )

    orders = generate_orders(
        customer_references,
        order_count=ORDER_COUNT,
        seed=SEED,
    )

    load_orders(
        clean_postgres_engine,
        orders,
        customer_references,
        batch_size=10,
    )

    return customer_references


def fetch_items(engine):
    with engine.connect() as connection:
        result = connection.execute(text("""
            SELECT
                order_item_id,
                order_id,
                product_id,
                quantity,
                unit_price
            FROM public.order_items
            ORDER BY order_item_id
        """))

        return [dict(row) for row in result.mappings()]


def test_order_item_workflow_end_to_end(
    clean_engine,
    clean_postgres_engine,
    seeded_parents,
):
    orders, products = extract_order_item_references(
        clean_postgres_engine
    )

    expected_items = generate_order_items(
        orders,
        products,
        seed=SEED,
    )

    expected_units = sum(
        item["quantity"] for item in expected_items
    )

    expected_value = sum(
        (
            item["quantity"] * item["unit_price"]
            for item in expected_items
        ),
        Decimal("0.00"),
    )

    result = seed_order_items(
        clean_postgres_engine,
        batch_size=10,
        seed=SEED,
    )

    assert result["orders"] == ORDER_COUNT
    assert result["products"] == PRODUCT_COUNT

    assert result["generated"] == len(expected_items)
    assert result["inserted"] == len(expected_items)
    assert result["skipped"] == 0

    assert result["total_units"] == expected_units
    assert result["total_order_value"] == expected_value

    # Verify the complete committed item population.
    assert fetch_items(clean_postgres_engine) == expected_items

    # Independently calculate totals from PostgreSQL.
    with clean_postgres_engine.connect() as connection:
        totals = connection.execute(text("""
            SELECT
                COUNT(*) AS total_items,
                COUNT(DISTINCT order_id) AS covered_orders,
                SUM(quantity) AS total_units,
                SUM(quantity * unit_price) AS total_value
            FROM public.order_items
        """)).mappings().one()

    assert totals["total_items"] == len(expected_items)
    assert totals["covered_orders"] == ORDER_COUNT
    assert totals["total_units"] == expected_units
    assert totals["total_value"] == expected_value

    # Verify both parent reference populations remain unchanged.
    assert extract_order_item_references(
        clean_postgres_engine
    ) == (orders, products)

    assert extract_customers(clean_engine) == seeded_parents


def test_order_item_workflow_idempotency(
    clean_postgres_engine,
    seeded_parents,
):
    first = seed_order_items(
        clean_postgres_engine,
        batch_size=10,
        seed=SEED,
    )

    original_items = fetch_items(clean_postgres_engine)

    second = seed_order_items(
        clean_postgres_engine,
        batch_size=7,
        seed=SEED,
    )

    assert first["inserted"] == first["generated"]

    assert second["inserted"] == 0
    assert second["skipped"] == first["generated"]

    assert second["generated"] == first["generated"]
    assert second["total_units"] == first["total_units"]

    assert (
        second["total_order_value"]
        == first["total_order_value"]
    )

    assert fetch_items(clean_postgres_engine) == original_items


def test_order_item_workflow_parent_expansion(
    clean_postgres_engine,
    seeded_parents,
):
    first = seed_order_items(
        clean_postgres_engine,
        batch_size=10,
        seed=SEED,
    )

    original_items = fetch_items(clean_postgres_engine)

    expanded_order_count = ORDER_COUNT * 2

    expanded_orders = generate_orders(
        seeded_parents,
        order_count=expanded_order_count,
        seed=SEED,
    )

    order_result = load_orders(
        clean_postgres_engine,
        expanded_orders,
        seeded_parents,
        batch_size=10,
    )

    assert order_result == {
        "inserted": ORDER_COUNT,
        "skipped": ORDER_COUNT,
    }

    second = seed_order_items(
        clean_postgres_engine,
        batch_size=10,
        seed=SEED,
    )

    expanded_items = fetch_items(clean_postgres_engine)

    assert second["orders"] == expanded_order_count
    assert second["generated"] > first["generated"]
    assert second["skipped"] == first["generated"]

    assert second["inserted"] == (
        second["generated"] - first["generated"]
    )

    assert len(expanded_items) == second["generated"]

    # The original item records must remain identical.
    assert (
        expanded_items[:len(original_items)]
        == original_items
    )

    orders, products = extract_order_item_references(
        clean_postgres_engine
    )

    expected_items = generate_order_items(
        orders,
        products,
        seed=SEED,
    )

    assert expanded_items == expected_items


def test_order_item_workflow_rejects_modified_items(
    clean_postgres_engine,
    seeded_parents,
):
    seed_order_items(
        clean_postgres_engine,
        batch_size=10,
        seed=SEED,
    )

    with clean_postgres_engine.begin() as connection:
        connection.execute(text("""
            UPDATE public.order_items
            SET quantity = CASE
                WHEN quantity = 4 THEN 1
                ELSE 4
            END
            WHERE order_item_id = 'OIT000001'
        """))

    stored_before_failure = fetch_items(
        clean_postgres_engine
    )

    with pytest.raises(
        ValueError,
        match="Conflicting order item data: OIT000001",
    ):
        seed_order_items(
            clean_postgres_engine,
            batch_size=10,
            seed=SEED,
        )

    # The failed invocation must not alter existing records.
    assert (
        fetch_items(clean_postgres_engine)
        == stored_before_failure
    )


def test_order_item_workflow_rejects_empty_orders(
    clean_postgres_engine,
):
    products = generate_products(
        PRODUCT_COUNT,
        seed=SEED,
    )

    load_products(
        clean_postgres_engine,
        products,
    )

    with pytest.raises(
        ValueError,
        match="No order records",
    ):
        seed_order_items(clean_postgres_engine)

    assert fetch_items(clean_postgres_engine) == []


def test_order_item_workflow_rejects_invalid_batch_size(
    clean_postgres_engine,
):
    with pytest.raises(
        ValueError,
        match="Batch size must be a positive integer",
    ):
        seed_order_items(
            clean_postgres_engine,
            batch_size=0,
        )


def test_order_item_workflow_rejects_invalid_seed(
    clean_postgres_engine,
):
    with pytest.raises(
        TypeError,
        match="Seed must be an integer",
    ):
        seed_order_items(
            clean_postgres_engine,
            seed=True,
        )