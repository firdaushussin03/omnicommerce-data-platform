"""PostgreSQL checks for the payment reconciliation inputs, using test data only."""

from decimal import Decimal

from sqlalchemy import event

# Reuse the guarded test catalog and five-order fixture from Step 3.9.6.
from integration_tests.test_load_payments import catalog, sample, seed
from reconciliation.payment_snapshot import SELECT_STORED_PAYMENTS, extract_payment_snapshot


def test_before_load(sample):
    engine, refs, rows = sample
    result = extract_payment_snapshot(engine)
    assert result.references == refs
    assert result.expected_payments == rows
    assert result.actual_payments == []
    assert result.actual_order_totals == []


def test_retry_and_refund_totals(sample):
    engine, refs, rows = sample
    seed(engine, refs, rows)
    result = extract_payment_snapshot(engine)
    assert result.actual_payments == result.expected_payments == rows
    totals = {row["order_id"]: row for row in result.actual_order_totals}
    assert len(totals) == 5
    assert totals["ORD000007"] == {
        "order_id": "ORD000007",
        "attempt_count": 2,
        "paid_count": 1,
        "attempted_value": Decimal("12.28"),
        "gross_captured": Decimal("6.14"),
        "refunded_value": Decimal("0.00"),
        "net_paid": Decimal("6.14"),
    }
    assert totals["ORD000014"]["gross_captured"] == Decimal("3.50")
    assert totals["ORD000014"]["refunded_value"] == Decimal("3.50")
    assert totals["ORD000014"]["net_paid"] == Decimal("0.00")
    assert sum(r["net_paid"] for r in totals.values()) == Decimal("703.94")
    assert all(isinstance(r["net_paid"], Decimal) for r in totals.values())


def test_changed_attempt_reaches_comparison(sample):
    engine, refs, rows = sample
    seed(engine, refs, rows)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "UPDATE public.payments SET amount = amount + 0.01 "
            "WHERE payment_id = 'PAY00000101'"
        )
    result = extract_payment_snapshot(engine)
    assert result.expected_payments[0]["amount"] == Decimal("697.80")
    assert result.actual_payments[0]["amount"] == Decimal("697.81")
    assert result.actual_order_totals[0]["net_paid"] == Decimal("697.81")


def test_concurrent_commit_is_visible_only_in_next_snapshot(sample):
    engine, refs, rows = sample
    seed(engine, refs, rows)
    settings = []

    def change_after_parent_read(conn, cursor, statement, parameters, context, many):
        if statement.strip() != SELECT_STORED_PAYMENTS.strip() or settings:
            return
        settings.append(tuple(conn.exec_driver_sql(
            "SELECT current_setting('transaction_read_only'), "
            "current_setting('transaction_isolation'), current_setting('TimeZone')"
        ).one()))
        with engine.begin() as writer:
            writer.exec_driver_sql("SET LOCAL lock_timeout = '2s'")
            writer.exec_driver_sql(
                "UPDATE public.payments SET amount = amount + 0.01 "
                "WHERE payment_id = 'PAY00000101'"
            )

    event.listen(engine, "before_cursor_execute", change_after_parent_read)
    try:
        first = extract_payment_snapshot(engine)
    finally:
        event.remove(engine, "before_cursor_execute", change_after_parent_read)

    second = extract_payment_snapshot(engine)
    assert settings == [("on", "repeatable read", "UTC")]
    assert first.actual_payments[0]["amount"] == Decimal("697.80")
    assert first.actual_order_totals[0]["net_paid"] == Decimal("697.80")
    assert second.actual_payments[0]["amount"] == Decimal("697.81")
    assert second.actual_order_totals[0]["net_paid"] == Decimal("697.81")


def test_shared_payment_engine_before_and_after_load(sample, monkeypatch):
    from reconciliation import payment_rules
    from reconciliation.configuration import load_dataset_config
    from reconciliation.engine import run_reconciliation
    from reconciliation.run_reconciliation import DATASET_CONFIGS

    engine, refs, rows = sample
    config = load_dataset_config(DATASET_CONFIGS["payments"])
    # Only the isolated five-order test uses these controls.
    monkeypatch.setattr(payment_rules, "INITIAL_PAYMENT_CONTROLS", {
        "parent_orders": 5, "covered_orders": 5, "attempts": 6,
        "statuses": {
            "PAID": {"count": 2, "amount": Decimal("703.94")},
            "FAILED": {"count": 2, "amount": Decimal("228.49")},
            "PENDING": {"count": 1, "amount": Decimal("2.37")},
            "REFUNDED": {"count": 1, "amount": Decimal("3.50")},
        },
    })
    before = run_reconciliation(engine, config)
    assert before["status"] == "FAIL"
    assert before["checks"]["key_coverage"]["details"]["missing"] == 6

    seed(engine, refs, rows)
    after = run_reconciliation(engine, config)
    assert after["status"] == "PASS"
    assert len(after["checks"]) == 9
    assert after["not_run"] == []

    # Two offsetting differences leave all dataset-level amounts unchanged.
    with engine.begin() as connection:
        connection.exec_driver_sql("""
            UPDATE public.payments
            SET amount = amount + CASE WHEN payment_id = 'PAY00000101'
                                       THEN 0.01 ELSE -0.01 END
            WHERE payment_id IN ('PAY00000101', 'PAY00000702')
        """)
    drift = run_reconciliation(engine, config)
    assert drift["status"] == "FAIL"
    checks = drift["checks"]
    assert checks["column_equality"]["details"]["changed_columns"]["amount"] == 2
    assert checks["order_level_totals"]["details"]["modified"] == 2
    assert checks["financial_totals"]["status"] == "PASS"
    assert checks["stored_payment_validation"]["status"] == "FAIL"
