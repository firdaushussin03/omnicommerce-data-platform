from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.sql.elements import TextClause

from extract_order_item_references import (
    SELECT_ORDER_REFERENCES,
    SELECT_PRODUCT_REFERENCES,
    normalize_order_references,
    normalize_product_references,
)
from generate_order_items import generate_order_items
from source_access import ecommerce_read_snapshot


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
    ORDER BY order_id
""")


@dataclass
class OrderItemSnapshot:
    orders: list[dict]
    products: list[dict]
    expected_items: list[dict]
    actual_items: list[dict]
    actual_order_totals: list[dict]


def read_records(
    connection: Connection,
    statement: TextClause,
) -> list[dict]:
    """Read records while preserving database scalar types."""

    return [
        dict(row)
        for row in connection.execute(statement).mappings()
    ]


def extract_order_item_snapshot(
    engine: Engine,
    *,
    seed: int = 42,
) -> OrderItemSnapshot:
    """Extract a consistent initial order item snapshot."""

    if type(seed) is not int:
        raise ValueError("Seed must be an integer.")

    with ecommerce_read_snapshot(engine) as connection:

        orders = normalize_order_references(
            read_records(
                connection,
                SELECT_ORDER_REFERENCES,
            )
        )

        products = normalize_product_references(
            read_records(
                connection,
                SELECT_PRODUCT_REFERENCES,
            )
        )

        actual_items = read_records(
            connection,
            SELECT_STORED_ITEMS,
        )

        actual_order_totals = read_records(
            connection,
            SELECT_ORDER_TOTALS,
        )

    expected_items = generate_order_items(
        orders=orders,
        products=products,
        seed=seed,
    )

    return OrderItemSnapshot(
        orders=orders,
        products=products,
        expected_items=expected_items,
        actual_items=actual_items,
        actual_order_totals=actual_order_totals,
    )


def extract_order_items_for_quality(
    engine: Engine,
) -> list[dict]:
    """Read actual order items for data quality validation."""

    with ecommerce_read_snapshot(engine) as connection:
        return read_records(
            connection,
            SELECT_STORED_ITEMS,
        )