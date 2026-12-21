"""Check the installed PostgreSQL indexes and the two payment lookup behaviours.

The fixtures use the isolated test database. A five-order sample is too small
to require the same query plans as the full development population.
"""

from decimal import Decimal

from extract_payment_references import extract_payment_references
from generate_payments import generate_payments
from integration_tests.test_load_payments import add_order, catalog, sample, seed


def index_details(engine, name):
    with engine.connect() as connection:
        row = connection.exec_driver_sql(
            """
            SELECT am.amname AS method, i.indisvalid AS valid,
                   i.indisready AS ready, i.indisunique AS is_unique,
                   i.indnatts AS total_columns, i.indnkeyatts AS key_columns,
                   pg_get_indexdef(i.indexrelid, 1, true) AS first_key,
                   CASE WHEN i.indnkeyatts > 1 THEN
                       pg_get_indexdef(i.indexrelid, 2, true)
                   END AS second_key,
                   pg_get_expr(i.indpred, i.indrelid) AS predicate
            FROM pg_index AS i
            JOIN pg_class AS c ON c.oid = i.indexrelid
            JOIN pg_am AS am ON am.oid = c.relam
            WHERE i.indrelid = 'public.payments'::regclass
              AND c.relname = %s
            """,
            (name,),
        ).mappings().one_or_none()

    assert row is not None, f"Missing {name}. Apply 08_create_payment_indexes.sql to test."
    assert row["method"] == "btree"
    assert row["valid"] and row["ready"]
    assert not row["is_unique"]
    assert row["total_columns"] == row["key_columns"]
    return row


def test_order_lookup_index(catalog):
    index = index_details(catalog, "idx_payments_order")
    assert index["key_columns"] == 1
    assert index["first_key"] == "order_id"
    assert index["predicate"] is None


def test_pending_queue_index(catalog):
    index = index_details(catalog, "idx_payments_pending_created")
    assert index["key_columns"] == 2
    assert (index["first_key"], index["second_key"]) == ("created_at", "payment_id")
    predicate = index["predicate"]
    assert predicate is not None
    # VARCHAR comparisons can appear as text casts in the PostgreSQL catalog.
    normalized = predicate.replace("::text", "").replace("(", "").replace(")", "")
    assert normalized == "payment_status = 'PENDING'"


def test_order_lookup_preserves_both_attempts(sample):
    engine, references, payments = sample
    seed(engine, references, payments)
    with engine.connect() as connection:
        rows = connection.exec_driver_sql("""
            SELECT payment_id, payment_status, amount
            FROM public.payments
            WHERE order_id = 'ORD000007'
            ORDER BY payment_id
        """).all()

    assert [tuple(row) for row in rows] == [
        ("PAY00000701", "FAILED", Decimal("6.14")),
        ("PAY00000702", "PAID", Decimal("6.14")),
    ]


def test_pending_queue_filters_and_breaks_timestamp_ties(sample):
    engine, _, _ = sample
    # The sample already has ORD000015 pending at the same checkout time.
    add_order(engine, 16, "PENDING", "12.34")
    references = extract_payment_references(engine)
    seed(engine, references, generate_payments(references, seed=42))
    with engine.connect() as connection:
        pending = connection.exec_driver_sql("""
            SELECT payment_id
            FROM public.payments
            WHERE payment_status = 'PENDING'
            ORDER BY created_at, payment_id
            LIMIT 50
        """).scalars().all()

    assert pending == ["PAY00001501", "PAY00001601"]
