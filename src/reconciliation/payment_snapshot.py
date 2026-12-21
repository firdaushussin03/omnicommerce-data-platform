"""Capture the three inputs to initial payment reconciliation in one snapshot."""

from dataclasses import dataclass

from extract_payment_references import (
    SELECT_PAYMENT_REFERENCES,
    normalize_payment_references,
)
from generate_payments import generate_payments
from source_access import ecommerce_read_snapshot


SELECT_STORED_PAYMENTS = """
    SELECT payment_id, order_id, amount, payment_method, payment_status,
           created_at, updated_at
    FROM public.payments
    ORDER BY payment_id
"""

# Keep each attempt once. A retry repeats the basket amount, but only
# the PAID attempt contributes to net cash under the full-refund model.
SELECT_ORDER_PAYMENT_TOTALS = """
    SELECT
        order_id,
        COUNT(*) AS attempt_count,
        COUNT(*) FILTER (WHERE payment_status = 'PAID') AS paid_count,
        SUM(amount) AS attempted_value,
        SUM(CASE WHEN payment_status IN ('PAID', 'REFUNDED')
                 THEN amount ELSE 0.00 END) AS gross_captured,
        SUM(CASE WHEN payment_status = 'REFUNDED'
                 THEN amount ELSE 0.00 END) AS refunded_value,
        SUM(CASE WHEN payment_status = 'PAID'
                 THEN amount ELSE 0.00 END) AS net_paid
    FROM public.payments
    GROUP BY order_id
    ORDER BY order_id
"""


@dataclass(frozen=True)
class PaymentSnapshot:
    references: list[dict]
    expected_payments: list[dict]
    actual_payments: list[dict]
    actual_order_totals: list[dict]


def extract_payment_snapshot(engine, *, seed: int = 42) -> PaymentSnapshot:
    """Read one committed PostgreSQL snapshot, then generate expected attempts.

    Empty or discrepant payment rows must reach the comparison layer unchanged.
    Missing or unusable parent orders prevent deterministic generation.
    """
    if engine.dialect.name != "postgresql":
        raise ValueError("Payment reconciliation requires PostgreSQL.")
    if type(seed) is not int:
        raise TypeError("Seed must be an integer.")

    snapshot_engine = engine.execution_options(isolation_level="REPEATABLE READ")
    with ecommerce_read_snapshot(snapshot_engine) as connection:
        references = normalize_payment_references(
            connection.exec_driver_sql(SELECT_PAYMENT_REFERENCES).mappings()
        )
        actual = [
            dict(row) for row in connection.exec_driver_sql(SELECT_STORED_PAYMENTS).mappings()
        ]
        totals = [
            dict(row) for row in connection.exec_driver_sql(SELECT_ORDER_PAYMENT_TOTALS).mappings()
        ]

    # Generation needs only the captured references. Release the DB snapshot first.
    return PaymentSnapshot(
        references=references,
        expected_payments=generate_payments(references, seed=seed),
        actual_payments=actual,
        actual_order_totals=totals,
    )
