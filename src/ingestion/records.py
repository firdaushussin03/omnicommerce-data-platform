"""The v1 source contract and its lossless JSON Lines representation."""

import json
from datetime import UTC, datetime
from decimal import Decimal

from reconciliation.normalization import normalize_value
from validation.schema_contracts import load_contract


class CheckFailed(ValueError):
    """An expected source or landing invariant failed."""


# Only these reviewed identifiers are used in SQL. The primary key comes first.
FIELDS = {
    "customers": ("customer_id", "full_name", "email", "created_at"),
    "customer_addresses": ("address_id", "customer_id", "city", "state", "postcode"),
    "products": ("product_id", "sku", "product_name", "unit_price", "is_active",
                 "created_at", "updated_at"),
    "orders": ("order_id", "customer_id", "order_date", "order_status", "updated_at"),
    "order_items": ("order_item_id", "order_id", "product_id", "quantity", "unit_price"),
    "payments": ("payment_id", "order_id", "amount", "payment_method",
                 "payment_status", "created_at", "updated_at"),
}
TYPES = {
    "created_at": "timestamp", "updated_at": "timestamp", "order_date": "timestamp",
    "amount": "decimal", "unit_price": "decimal", "quantity": "integer",
    "is_active": "boolean",
}


def columns(table):
    return {name: TYPES.get(name, "string") for name in FIELDS[table]}


def check_contract(tables):
    contract = load_contract()
    for source, names in tables.items():
        if set(names) != set(contract[source]):
            raise CheckFailed("Unexpected table list")
        for table in names:
            if set(FIELDS[table]) != set(contract[source][table]["columns"]):
                raise CheckFailed("Projection differs from source contract")


def prepare(table, record):
    row = dict(record)
    if row.keys() != columns(table).keys():
        raise CheckFailed("Unexpected source columns")
    if table == "customers":
        # The CRM seed stores UTC wall time in a timezone-naive MySQL DATETIME.
        stamp = row["created_at"]
        if isinstance(stamp, datetime) and stamp.tzinfo is None:
            row["created_at"] = stamp.replace(tzinfo=UTC)
    return row


def money(value):
    if not isinstance(value, Decimal) or not value.is_finite():
        raise CheckFailed("Expected exact money")
    result = format(value, ".2f")
    if Decimal(result) != value:
        raise CheckFailed("Fractional sen")
    return result


def encode(table, row):
    output = {}
    for name, kind in columns(table).items():
        value = normalize_value(row[name], kind)
        if kind == "timestamp":
            value = value.isoformat(timespec="microseconds")
        elif kind == "decimal":
            value = money(value)
        output[name] = value
    return (json.dumps(output, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def decode(table, line):
    try:
        row = json.loads(line)
        if not isinstance(row, dict) or tuple(row) != FIELDS[table]:
            raise CheckFailed("Unexpected raw columns")
        for name, kind in columns(table).items():
            if kind == "timestamp":
                row[name] = datetime.fromisoformat(row[name])
            elif kind == "decimal":
                if not isinstance(row[name], str):
                    raise CheckFailed("Expected decimal string")
                row[name] = Decimal(row[name])
        if encode(table, row) != line:
            raise CheckFailed("Noncanonical record")
        return row
    except (ValueError, TypeError, ArithmeticError, OverflowError) as exc:
        raise CheckFailed("Invalid raw record") from exc
