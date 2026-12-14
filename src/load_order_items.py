from decimal import Decimal

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection, Engine

from extract_order_item_references import (
    SELECT_ORDER_REFERENCES,
    SELECT_PRODUCT_REFERENCES,
    normalize_order_references,
    normalize_product_references,
)

from validate_order_items import validate_order_items


SELECT_ORDER_ITEMS = text("""
    SELECT
        order_item_id,
        order_id,
        product_id,
        quantity,
        unit_price
    FROM public.order_items
    WHERE order_item_id IN :item_ids
""").bindparams(
    bindparam("item_ids", expanding=True)
)


INSERT_ORDER_ITEMS = text("""
    INSERT INTO public.order_items (
        order_item_id,
        order_id,
        product_id,
        quantity,
        unit_price
    )
    VALUES (
        :order_item_id,
        :order_id,
        :product_id,
        :quantity,
        :unit_price
    )
""")


SELECT_ITEM_TOTALS = text("""
    SELECT
        COUNT(*) AS total_items,
        COALESCE(SUM(quantity), 0) AS total_units,
        COALESCE(
            SUM(quantity * unit_price),
            0
        ) AS total_order_value
    FROM public.order_items
""")


def _fetch_order_items(
    connection: Connection,
    item_ids: list[str],
) -> dict[str, dict]:
    """Retrieve stored order items by identifier."""

    result = connection.execute(
        SELECT_ORDER_ITEMS,
        {"item_ids": item_ids},
    )

    return {
        row["order_item_id"]: dict(row)
        for row in result.mappings()
    }


def _verify_parent_references(
    connection: Connection,
    orders: list[dict],
    products: list[dict],
) -> None:
    """Verify supplied references against current stored parents."""

    stored_orders = normalize_order_references(
        connection.execute(
            SELECT_ORDER_REFERENCES
        ).mappings()
    )

    stored_products = normalize_product_references(
        connection.execute(
            SELECT_PRODUCT_REFERENCES
        ).mappings()
    )

    expected_order_index = {
        order["order_id"]: order
        for order in normalize_order_references(orders)
    }

    stored_order_index = {
        order["order_id"]: order
        for order in stored_orders
    }

    expected_product_index = {
        product["product_id"]: product
        for product in normalize_product_references(products)
    }

    stored_product_index = {
        product["product_id"]: product
        for product in stored_products
    }

    if stored_order_index != expected_order_index:
        raise ValueError(
            "Stored order references differ from supplied references."
        )

    if stored_product_index != expected_product_index:
        raise ValueError(
            "Stored product references differ from supplied references."
        )


def _verify_existing_population(
    connection: Connection,
    expected_ids: set[str],
) -> None:
    """Reject stored item identifiers outside the target dataset."""

    existing_ids = set(
        connection.execute(
            text("""
                SELECT order_item_id
                FROM public.order_items
            """)
        ).scalars()
    )

    unexpected_ids = existing_ids - expected_ids

    if unexpected_ids:
        raise ValueError(
            "Existing order items outside the target dataset: "
            f"{sorted(unexpected_ids)[:5]}"
        )


def _verify_final_totals(
    connection: Connection,
    order_items: list[dict],
) -> None:
    """Reconcile record, quantity and monetary totals."""

    expected_totals = {
        "total_items": len(order_items),

        "total_units": sum(
            item["quantity"]
            for item in order_items
        ),

        "total_order_value": sum(
            (
                item["quantity"] * item["unit_price"]
                for item in order_items
            ),
            Decimal("0.00"),
        ),
    }

    stored_totals = dict(
        connection.execute(
            SELECT_ITEM_TOTALS
        ).mappings().one()
    )

    if stored_totals != expected_totals:
        raise RuntimeError(
            "Final order item totals reconciliation failed. "
            f"Expected: {expected_totals}. "
            f"Stored: {stored_totals}."
        )


def load_order_items(
    engine: Engine,
    order_items: list[dict],
    orders: list[dict],
    products: list[dict],
    batch_size: int = 1000,
) -> dict[str, int]:
    """Load a complete initial order item population transactionally."""

    if type(batch_size) is not int or batch_size <= 0:
        raise ValueError(
            "Batch size must be a positive integer."
        )

    if engine.dialect.name != "postgresql":
        raise ValueError(
            "Order item loading requires a PostgreSQL engine."
        )

    if not isinstance(order_items, list):
        raise TypeError("Order items must be a list.")

    validate_order_items(
        order_items=order_items,
        orders=orders,
        products=products,
        expected_count=len(order_items),
    )

    expected_ids = {
        item["order_item_id"]
        for item in order_items
    }

    inserted = 0
    skipped = 0

    with engine.begin() as connection:

        connection.execute(
            text("SET LOCAL TIME ZONE 'UTC'")
        )

        connection.execute(
            text("SET LOCAL lock_timeout = '5s'")
        )

        # Protect the reference snapshot during initial seeding.
        connection.execute(text("""
            LOCK TABLE public.orders, public.products
            IN SHARE MODE
        """))

        # Serialize order item writers during reconciliation.
        connection.execute(text("""
            LOCK TABLE public.order_items
            IN SHARE ROW EXCLUSIVE MODE
        """))

        _verify_parent_references(
            connection,
            orders,
            products,
        )

        _verify_existing_population(
            connection,
            expected_ids,
        )

        for start in range(
            0,
            len(order_items),
            batch_size,
        ):
            batch = order_items[
                start:start + batch_size
            ]

            item_ids = [
                item["order_item_id"]
                for item in batch
            ]

            existing_items = _fetch_order_items(
                connection,
                item_ids,
            )

            new_items = []

            for item in batch:

                item_id = item["order_item_id"]
                existing = existing_items.get(item_id)

                if existing is None:
                    new_items.append(item)

                else:
                    if existing != item:
                        raise ValueError(
                            "Conflicting order item data: "
                            f"{item_id}"
                        )

                    skipped += 1

            if new_items:
                connection.execute(
                    INSERT_ORDER_ITEMS,
                    new_items,
                )

                inserted += len(new_items)

            stored_items = _fetch_order_items(
                connection,
                item_ids,
            )

            expected_items = {
                item["order_item_id"]: item
                for item in batch
            }

            if stored_items != expected_items:
                raise RuntimeError(
                    "Order item batch reconciliation failed "
                    f"at offset {start}."
                )

        _verify_final_totals(
            connection,
            order_items,
        )

    return {
        "inserted": inserted,
        "skipped": skipped,
    }