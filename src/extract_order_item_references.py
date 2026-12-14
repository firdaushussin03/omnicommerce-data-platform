import re
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.engine import Engine


ORDER_ID_PATTERN = re.compile(r"ORD[0-9]{6}")
PRODUCT_ID_PATTERN = re.compile(r"PROD[0-9]{5,16}")

MAX_UNIT_PRICE = Decimal("9999999999.99")
CENT = Decimal("0.01")


SELECT_ORDER_REFERENCES = text("""
    SELECT
        order_id,
        order_date
    FROM public.orders
    ORDER BY order_id
""")


SELECT_PRODUCT_REFERENCES = text("""
    SELECT
        product_id,
        unit_price,
        is_active,
        created_at
    FROM public.products
    ORDER BY product_id
""")


def _normalize_timestamp(
    value: object,
    field_name: str,
) -> datetime:
    """Validate and normalize a PostgreSQL timestamp to UTC."""

    if not isinstance(value, datetime):
        raise ValueError(f"{field_name} must be a datetime.")

    if value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware.")

    if value.microsecond != 0:
        raise ValueError(
            f"{field_name} must use whole-second precision."
        )

    return value.astimezone(timezone.utc)


def normalize_order_references(
    rows: Iterable[Mapping],
) -> list[dict]:
    """Validate and normalize extracted order references."""

    orders = []
    seen_ids = set()

    for row in rows:
        order_id = row.get("order_id")

        if (
            not isinstance(order_id, str)
            or not ORDER_ID_PATTERN.fullmatch(order_id)
            or order_id == "ORD000000"
        ):
            raise ValueError(f"Invalid order ID: {order_id}")

        if order_id in seen_ids:
            raise ValueError(f"Duplicate order ID: {order_id}")

        order_date = _normalize_timestamp(
            row.get("order_date"),
            "order_date",
        )

        orders.append({
            "order_id": order_id,
            "order_date": order_date,
        })

        seen_ids.add(order_id)

    if not orders:
        raise ValueError("No order records available.")

    return orders


def normalize_product_references(
    rows: Iterable[Mapping],
) -> list[dict]:
    """Validate and normalize extracted product references."""

    products = []
    seen_ids = set()

    for row in rows:
        product_id = row.get("product_id")
        unit_price = row.get("unit_price")
        is_active = row.get("is_active")

        if (
            not isinstance(product_id, str)
            or not PRODUCT_ID_PATTERN.fullmatch(product_id)
        ):
            raise ValueError(f"Invalid product ID: {product_id}")

        if product_id in seen_ids:
            raise ValueError(f"Duplicate product ID: {product_id}")

        if (
            not isinstance(unit_price, Decimal)
            or not unit_price.is_finite()
            or unit_price < 0
            or unit_price > MAX_UNIT_PRICE
            or unit_price != unit_price.quantize(CENT)
        ):
            raise ValueError(
                f"Invalid product price: {product_id}"
            )

        if type(is_active) is not bool:
            raise ValueError(
                f"Invalid product activity status: {product_id}"
            )

        created_at = _normalize_timestamp(
            row.get("created_at"),
            "created_at",
        )

        products.append({
            "product_id": product_id,
            "unit_price": unit_price.quantize(CENT),
            "is_active": is_active,
            "created_at": created_at,
        })

        seen_ids.add(product_id)

    if not products:
        raise ValueError("No product records available.")

    return products


def extract_order_item_references(
    engine: Engine,
) -> tuple[list[dict], list[dict]]:
    """Extract order and product references from one snapshot."""

    if engine.dialect.name != "postgresql":
        raise ValueError(
            "Order item extraction requires a PostgreSQL engine."
        )

    with engine.begin() as connection:
        connection.execute(text("""
            SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
        """))

        connection.execute(
            text("SET LOCAL TIME ZONE 'UTC'")
        )

        order_result = connection.execute(
            SELECT_ORDER_REFERENCES
        )

        orders = normalize_order_references(
            order_result.mappings()
        )

        product_result = connection.execute(
            SELECT_PRODUCT_REFERENCES
        )

        products = normalize_product_references(
            product_result.mappings()
        )

    return orders, products