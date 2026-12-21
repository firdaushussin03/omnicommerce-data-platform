"""Insert a complete payment seed in batches under one PostgreSQL transaction."""

from decimal import Decimal

from sqlalchemy import text

from extract_payment_references import (
    SELECT_PAYMENT_REFERENCES,
    normalize_payment_references,
)
from validate_payments import validate_payments


# Require an explicit match between the requested environment and connection.
_TARGETS = {
    "test": ("127.0.0.1", 5440, "omnicommerce_ecommerce_test", "ecommerce_test_user"),
    "development": ("127.0.0.1", 5439, "omnicommerce_ecommerce", "ecommerce_user"),
}

_SELECT_PAYMENTS = """
    SELECT payment_id, order_id, amount, payment_method,
           payment_status, created_at, updated_at
    FROM public.payments
"""

_INSERT_PAYMENTS = text("""
    INSERT INTO public.payments (
        payment_id, order_id, amount, payment_method,
        payment_status, created_at, updated_at
    ) VALUES (
        :payment_id, :order_id, :amount, :payment_method,
        :payment_status, :created_at, :updated_at
    )
""")


def _check_target(engine, target):
    if engine.dialect.name != "postgresql":
        raise ValueError("Payment loading requires PostgreSQL.")
    if target not in _TARGETS:
        raise ValueError("Unknown payment database target.")
    url = engine.url
    if (url.host, url.port, url.database, url.username) != _TARGETS[target]:
        raise ValueError("Unsafe payment database target.")


def _lock_and_check_references(connection, target, references):
    identity = connection.exec_driver_sql(
        "SELECT current_database(), current_user"
    ).one()
    if tuple(identity) != _TARGETS[target][2:]:
        raise ValueError("Unexpected PostgreSQL identity.")

    # This bounded seed job allows readers but prevents concurrent changes
    # between the basket check, the inserts and the final readback.
    connection.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
    connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
    connection.exec_driver_sql("LOCK TABLE public.orders, public.order_items IN SHARE MODE")
    connection.exec_driver_sql("LOCK TABLE public.payments IN SHARE ROW EXCLUSIVE MODE")
    current = normalize_payment_references(
        connection.exec_driver_sql(SELECT_PAYMENT_REFERENCES).mappings()
    )
    if current != references:
        raise ValueError("Payment references changed. Extract the order baskets again.")


def _insert_missing(connection, rows, expected, batch_size):
    existing = {
        row["payment_id"]: dict(row)
        for row in connection.exec_driver_sql(_SELECT_PAYMENTS).mappings()
    }
    unexpected = existing.keys() - expected.keys()
    if unexpected:
        raise ValueError(f"Unexpected stored payment IDs: {sorted(unexpected)[:5]}")

    inserted = 0
    for start in range(0, len(rows), batch_size):
        missing = []
        for row in rows[start:start + batch_size]:
            key = row["payment_id"]
            if key not in existing:
                missing.append(row)
            elif existing[key] != row:
                raise ValueError(f"Conflicting stored payment: {key}")
        if missing:
            connection.execute(_INSERT_PAYMENTS, missing)
            inserted += len(missing)
    return inserted


def _verify_stored(connection, expected):
    """Check every field before commit, including rows from earlier batches."""
    count = 0
    net_paid = Decimal("0.00")
    for row in connection.exec_driver_sql(_SELECT_PAYMENTS).mappings():
        key = row["payment_id"]
        if dict(row) != expected.get(key):
            raise RuntimeError(f"Payment readback mismatch: {key}")
        count += 1
        if row["payment_status"] == "PAID":
            net_paid += row["amount"]

    # Both sides have unique payment IDs (validator and PostgreSQL primary key).
    if count != len(expected):
        raise RuntimeError("Payment readback count mismatch.")
    return net_paid


def load_payments(engine, payments, references, batch_size=1000, *, target):
    """Load a full initial snapshot. Never delete rows or overwrite conflicts.

    Use the same order references that were passed to generate_payments.
    The caller explicitly selects 'test' or 'development'.
    """
    _check_target(engine, target)
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("batch_size must be a positive integer.")

    orders = normalize_payment_references(references)
    rows = list(payments)
    validate_payments(rows, orders)
    expected = {row["payment_id"]: row for row in rows}

    # Force transactional execution even if the supplied engine uses autocommit.
    transactional = engine.execution_options(isolation_level="READ COMMITTED")
    with transactional.begin() as connection:
        _lock_and_check_references(connection, target, orders)
        inserted = _insert_missing(connection, rows, expected, batch_size)
        net_paid = _verify_stored(connection, expected)

    return {
        "inserted": inserted,
        "skipped": len(rows) - inserted,
        "total": len(rows),
        "net_paid": net_paid,
    }
