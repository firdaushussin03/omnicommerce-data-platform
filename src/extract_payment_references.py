"""Read one payment reference per order from PostgreSQL."""

from datetime import datetime, timezone
from decimal import Decimal
from re import fullmatch
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


SNAPSHOT_CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)
ORDER_STATUSES = {"PENDING", "CONFIRMED", "SHIPPED", "DELIVERED", "CANCELLED"}
MAX_AMOUNT = Decimal("9999999999.99")  # NUMERIC(12, 2)

# Group the item lines first. A missing group must still produce an order
# so that validation can flag the missing basket.
SELECT_PAYMENT_REFERENCES = """
    WITH baskets AS (
        SELECT
            order_id,
            COUNT(*) AS item_count,
            SUM(quantity) AS total_units,
            SUM(quantity * unit_price) AS order_value
        FROM public.order_items
        GROUP BY order_id
    )
    SELECT
        o.order_id,
        o.order_status,
        o.order_date,
        o.updated_at,
        b.item_count,
        b.total_units,
        b.order_value
    FROM public.orders AS o
    LEFT JOIN baskets AS b ON b.order_id = o.order_id
    ORDER BY o.order_id
"""


def _utc(value, field, order_id):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError(f"{order_id}: {field} must be timezone-aware.")
    return value.astimezone(timezone.utc)


def normalize_payment_references(rows) -> list[dict]:
    """Validate the initial snapshot without rounding or changing input rows."""
    references = []
    seen = set()
    for row in rows:
        order_id = row.get("order_id")
        if not isinstance(order_id, str) or not fullmatch(r"ORD[0-9]{6}", order_id):
            raise ValueError(f"Invalid order_id: {order_id!r}")
        if order_id in seen:
            raise ValueError(f"Duplicate order_id: {order_id}")
        seen.add(order_id)

        status = row.get("order_status")
        if not isinstance(status, str) or status not in ORDER_STATUSES:
            raise ValueError(f"{order_id}: invalid order_status.")
        ordered = _utc(row.get("order_date"), "order_date", order_id)
        updated = _utc(row.get("updated_at"), "updated_at", order_id)
        if not ordered <= updated < SNAPSHOT_CUTOFF:
            raise ValueError(f"{order_id}: invalid order chronology or cutoff.")

        count = row.get("item_count")
        units = row.get("total_units")
        if type(count) is not int or count < 1:
            raise ValueError(f"{order_id}: missing basket or invalid item_count.")
        if type(units) is not int or units < count:
            raise ValueError(f"{order_id}: invalid total_units.")

        value = row.get("order_value")
        if (
            not isinstance(value, Decimal)
            or not value.is_finite()
            or not Decimal("0") < value <= MAX_AMOUNT
            or value != value.quantize(Decimal("0.01"))
        ):
            raise ValueError(f"{order_id}: invalid order_value for payment amount.")

        references.append({
            "order_id": order_id,
            "order_status": status,
            "order_date": ordered,
            "updated_at": updated,
            "item_count": count,
            "total_units": units,
            "order_value": value,
        })

    if not references:
        raise ValueError("No orders available for payment generation.")
    return sorted(references, key=lambda row: row["order_id"])


def extract_payment_references(engine: "Engine") -> list[dict]:
    """Read the committed order and item data in one SQL statement."""
    if engine.dialect.name != "postgresql":
        raise ValueError("Payment reference extraction requires PostgreSQL.")
    with engine.begin() as connection:
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        connection.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
        rows = connection.exec_driver_sql(SELECT_PAYMENT_REFERENCES).mappings()
        return normalize_payment_references(rows)
