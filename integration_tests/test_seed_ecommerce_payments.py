"""Exercise the complete seeding command against the two test databases."""

import subprocess
import sys
from decimal import Decimal

import pytest

import seed_ecommerce as workflow
from extract_payment_references import extract_payment_references
from generate_payments import generate_payments
from integration_tests.test_load_payments import read_payments
from integration_tests.test_seed_ecommerce_orders import (
    fetch_order_items,
    fetch_population,
    seed_environment,
    seeded_environment,
)


def run_seed(*, orders=100, batch_size=25, payments=True):
    workflow.seed_ecommerce(
        product_count=10, order_count=orders, batch_size=batch_size,
        include_order_items=True, include_payments=payments, target="test", seed=42,
    )


def expected_attempts(engine):
    return generate_payments(extract_payment_references(engine), seed=42)


def test_payment_opt_in_and_idempotent_rerun(seeded_environment, capsys):
    _, engine = seeded_environment
    run_seed(payments=False)
    assert read_payments(engine) == []
    original = fetch_order_items(engine)
    expected = expected_attempts(engine)
    net = sum((p["amount"] for p in expected if p["payment_status"] == "PAID"),
              Decimal("0.00"))
    capsys.readouterr()

    run_seed()
    summary = capsys.readouterr().out.split("\nPayments\n")[1].splitlines()
    assert f"  Inserted: {len(expected):,}" in summary
    assert "  Skipped: 0" in summary
    assert f"  Net paid: RM {net:,.2f}" in summary
    assert read_payments(engine) == expected

    run_seed(batch_size=7)
    rerun = capsys.readouterr().out.split("\nPayments\n")[1].splitlines()
    assert "  Inserted: 0" in rerun
    assert f"  Skipped: {len(expected):,}" in rerun
    assert read_payments(engine) == expected
    assert fetch_order_items(engine) == original


def test_existing_modes_leave_payments_untouched(seeded_environment, monkeypatch):
    _, engine = seeded_environment
    run_seed()
    original = read_payments(engine)
    assert original

    def unexpected(**kwargs):
        pytest.fail("The payment stage must be opt-in.")

    monkeypatch.setattr(workflow, "seed_payments", unexpected)
    for options in ({}, {"order_count": 100},
                    {"order_count": 100, "include_order_items": True}):
        workflow.seed_ecommerce(product_count=10, batch_size=25, target="test", **options)
        assert read_payments(engine) == original


def test_expand_and_reject_shrink(seeded_environment):
    _, engine = seeded_environment
    run_seed()
    original = read_payments(engine)
    run_seed(orders=200)
    expanded = read_payments(engine)
    assert expanded == expected_attempts(engine)
    assert expanded[:len(original)] == original
    assert len({row["order_id"] for row in expanded}) == 200
    with pytest.raises(ValueError, match="Existing orders outside"):
        run_seed()
    assert read_payments(engine) == expanded


def test_payment_conflict_rolls_back_only_payment_stage(seeded_environment):
    _, engine = seeded_environment
    run_seed()
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "DELETE FROM public.payments WHERE payment_id = 'PAY00000101'"
        )
        connection.exec_driver_sql("""
            UPDATE public.payments SET amount = amount + 0.01
            WHERE payment_id = 'PAY00010001'
        """)
    before = read_payments(engine)
    with pytest.raises(ValueError, match="Conflicting stored payment: PAY00010001"):
        run_seed(orders=200, batch_size=7)
    # The first batch filled the gap. The later conflict must undo that insert.
    assert read_payments(engine) == before
    assert fetch_population(engine) == {"products": 10, "orders": 200}
    assert len(extract_payment_references(engine)) == 200


def test_item_failure_prevents_payment_stage(seeded_environment, monkeypatch):
    _, engine = seeded_environment

    def fail_items(**kwargs):
        raise RuntimeError("Simulated item failure")

    def unexpected(**kwargs):
        pytest.fail("The item stage failed.")

    monkeypatch.setattr(workflow, "seed_order_items", fail_items)
    monkeypatch.setattr(workflow, "seed_payments", unexpected)
    with pytest.raises(RuntimeError, match="Simulated item failure"):
        run_seed()
    assert read_payments(engine) == []


def test_payment_cli(seeded_environment):
    _, engine = seeded_environment
    result = subprocess.run(
        [sys.executable, workflow.__file__, "--product-count", "10",
         "--order-count", "100", "--include-order-items", "--include-payments",
         "--batch-size", "7", "--target", "test"],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "PASS: Payment loading and readback successful." in result.stdout
    assert read_payments(engine) == expected_attempts(engine)


def test_cli_requires_items():
    result = subprocess.run(
        [sys.executable, workflow.__file__, "--target", "test",
         "--order-count", "100", "--include-payments"],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 2
    assert "--include-payments requires --include-order-items" in result.stderr
