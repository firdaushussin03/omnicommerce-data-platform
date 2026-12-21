"""Use the existing isolated PostgreSQL fixture. Never seed development here."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text

import load_payments as loader
from extract_payment_references import extract_payment_references
from generate_payments import generate_payments
from generate_products import generate_products
from load_products import load_products


def add_order(engine, number, status, amount):
    start = datetime(2026, 9, 1, 12, tzinfo=timezone.utc)
    end = start if status == "PENDING" else start + timedelta(days=2)
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO public.orders
                (order_id, customer_id, order_date, order_status, updated_at)
            VALUES (:order_id, 'CUST00001', :created, :status, :updated)
        """), {
            "order_id": f"ORD{number:06d}", "created": start,
            "status": status, "updated": end,
        })
        connection.execute(text("""
            INSERT INTO public.order_items
                (order_item_id, order_id, product_id, quantity, unit_price)
            VALUES (:item_id, :order_id, 'PROD00001', 1, :amount)
        """), {
            "item_id": f"OIT{number:06d}", "order_id": f"ORD{number:06d}",
            "amount": Decimal(amount),
        })


@pytest.fixture
def catalog(clean_postgres_engine):
    engine = clean_postgres_engine
    url = engine.url
    if (url.host, url.port, url.database, url.username) != (
        "127.0.0.1", 5440, "omnicommerce_ecommerce_test", "ecommerce_test_user",
    ):
        pytest.fail("Unsafe test target.")
    with engine.connect() as connection:
        actual = connection.exec_driver_sql("SELECT current_database(), current_user").one()
        if tuple(actual) != (url.database, url.username):
            pytest.fail("Unexpected PostgreSQL test identity.")
    load_products(engine=engine, products=generate_products(product_count=10, seed=42),
                  batch_size=10)
    return engine


@pytest.fixture
def sample(catalog):
    add_order(catalog, 1, "DELIVERED", "697.80")
    add_order(catalog, 7, "DELIVERED", "6.14")    # FAILED, PAID
    add_order(catalog, 8, "CANCELLED", "222.35")  # FAILED
    add_order(catalog, 14, "CANCELLED", "3.50")   # REFUNDED
    add_order(catalog, 15, "PENDING", "2.37")
    refs = extract_payment_references(catalog)
    return catalog, refs, generate_payments(refs, seed=42)


def read_payments(engine):
    with engine.connect() as connection:
        rows = connection.exec_driver_sql("""
            SELECT payment_id, order_id, amount, payment_method,
                   payment_status, created_at, updated_at
            FROM public.payments ORDER BY payment_id
        """)
        return [dict(row) for row in rows.mappings()]


def seed(engine, refs, rows, size=2):
    return loader.load_payments(
        engine=engine, payments=rows, references=refs, batch_size=size, target="test"
    )


def test_insert_and_net_paid(sample):
    engine, refs, rows = sample
    result = seed(engine, refs, rows)
    assert result == {
        "inserted": 6, "skipped": 0, "total": 6, "net_paid": Decimal("703.94"),
    }
    assert read_payments(engine) == rows


def test_rerun_different_order_and_batch_size(sample):
    engine, refs, rows = sample
    seed(engine, refs, rows)
    result = seed(engine, reversed(refs), reversed(rows), 1)
    assert (result["inserted"], result["skipped"]) == (0, 6)
    assert read_payments(engine) == rows


def test_fill_missing_retry_only(sample):
    engine, refs, rows = sample
    seed(engine, refs, rows)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "DELETE FROM public.payments WHERE payment_id = 'PAY00000702'"
        )
    result = seed(engine, refs, rows, 4)
    assert (result["inserted"], result["skipped"]) == (1, 5)
    assert read_payments(engine) == rows


def test_expand_then_reject_shrink(sample):
    engine, refs, rows = sample
    seed(engine, refs, rows)
    add_order(engine, 16, "DELIVERED", "11.00")
    expanded_refs = extract_payment_references(engine)
    expanded = generate_payments(expanded_refs)
    result = seed(engine, expanded_refs, expanded)
    assert result["skipped"] == len(rows)
    assert result["inserted"] == len(expanded) - len(rows)
    with pytest.raises(ValueError, match="references changed"):
        seed(engine, refs, rows)
    assert read_payments(engine) == expanded


def test_unexpected_stored_attempt_is_preserved(sample):
    engine, refs, rows = sample
    seed(engine, refs, rows)
    # A single paid attempt is business-valid but omits an existing retry.
    replacement = [row for row in rows if row["order_id"] != "ORD000007"]
    replacement.append({**rows[1], "payment_status": "PAID"})
    with pytest.raises(ValueError, match="Unexpected stored payment IDs"):
        seed(engine, refs, replacement)
    assert read_payments(engine) == rows


@pytest.mark.parametrize("assignment", [
    "payment_method = 'CARD'",
    "amount = amount + 0.01",
    "payment_status = 'FAILED'",
    "order_id = 'ORD000007'",
    "created_at = created_at - INTERVAL '1 second'",
    "updated_at = updated_at + INTERVAL '1 second'",
])
def test_all_non_key_conflicts_are_preserved(sample, assignment):
    engine, refs, rows = sample
    seed(engine, refs, rows)
    with engine.begin() as connection:
        # The assignment comes only from the six fixed test cases above.
        connection.exec_driver_sql(
            f"UPDATE public.payments SET {assignment} WHERE payment_id = 'PAY00000101'"
        )
    before = read_payments(engine)
    with pytest.raises(ValueError, match="Conflicting stored payment"):
        seed(engine, refs, rows)
    assert read_payments(engine) == before


def test_later_conflict_rolls_back_earlier_batches(sample):
    engine, refs, rows = sample
    seed(engine, refs, rows)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "DELETE FROM public.payments WHERE payment_id <> 'PAY00001501'"
        )
        connection.exec_driver_sql("UPDATE public.payments SET amount = amount + 0.01")
    before = read_payments(engine)
    with pytest.raises(ValueError, match="Conflicting stored payment: PAY00001501"):
        seed(engine, refs, rows, 2)
    assert read_payments(engine) == before


def test_basket_changes_before_write(sample):
    engine, refs, rows = sample
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "UPDATE public.order_items SET quantity = 2 WHERE order_id = 'ORD000001'"
        )
    with pytest.raises(ValueError, match="references changed"):
        seed(engine, refs, rows)
    assert read_payments(engine) == []


def test_changed_order_before_write(sample):
    engine, refs, rows = sample
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "UPDATE public.orders SET order_status = 'SHIPPED' WHERE order_id = 'ORD000001'"
        )
    with pytest.raises(ValueError, match="references changed"):
        seed(engine, refs, rows)
    assert read_payments(engine) == []


@pytest.mark.parametrize("problem", ["empty", "duplicate", "one_sen", "missing_order"])
def test_invalid_input_never_commits(sample, problem):
    engine, refs, rows = sample
    if problem == "empty":
        rows = []
    elif problem == "duplicate":
        rows.append(rows[0])
    elif problem == "one_sen":
        rows[0]["amount"] += Decimal("0.01")
    else:
        rows.pop()
    with pytest.raises(ValueError):
        seed(engine, refs, rows)
    assert read_payments(engine) == []


def test_final_readback_mismatch_rolls_back(sample, monkeypatch):
    engine, refs, rows = sample
    original = loader._verify_stored

    def corrupt_first_amount(connection, expected):
        connection.exec_driver_sql(
            "UPDATE public.payments SET amount = amount + 0.01 WHERE payment_id = 'PAY00000101'"
        )
        return original(connection, expected)

    monkeypatch.setattr(loader, "_verify_stored", corrupt_first_amount)
    with pytest.raises(RuntimeError, match="Payment readback mismatch"):
        seed(engine, refs, rows)
    assert read_payments(engine) == []


def test_final_readback_missing_row_rolls_back(sample, monkeypatch):
    engine, refs, rows = sample
    original = loader._verify_stored

    def remove_last(connection, expected):
        connection.exec_driver_sql(
            "DELETE FROM public.payments WHERE payment_id = 'PAY00001501'"
        )
        return original(connection, expected)

    monkeypatch.setattr(loader, "_verify_stored", remove_last)
    with pytest.raises(RuntimeError, match="Payment readback count mismatch"):
        seed(engine, refs, rows)
    assert read_payments(engine) == []
