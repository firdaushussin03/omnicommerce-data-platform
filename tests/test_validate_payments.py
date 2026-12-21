"""Independent fixtures for valid and invalid payment lifecycles."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase

from generate_payments import generate_payments
from validate_payments import validate_payments


START = datetime(2026, 9, 1, 13, 30, 34, tzinfo=timezone.utc)
END = START + timedelta(minutes=15)


def order(number=1, status="DELIVERED", end=END):
    return {
        "order_id": f"ORD{number:06d}",
        "order_status": status,
        "order_date": START,
        "updated_at": end,
        "item_count": 3,
        "total_units": 3,
        "order_value": Decimal("697.80"),
    }


def attempt(number=1, status="PAID", index=1, **changes):
    return {
        "payment_id": f"PAY{number:06d}{index:02d}",
        "order_id": f"ORD{number:06d}",
        "amount": Decimal("697.80"),
        "payment_method": "FPX",
        "payment_status": status,
        "created_at": START,
        "updated_at": START + timedelta(seconds=10),
        **changes,
    }


def retry(**changes):
    values = {"created_at": START + timedelta(seconds=20), "updated_at": END}
    return attempt(index=2, **(values | changes))


class TestValidatePayments(TestCase):
    def test_generated_sample(self):
        states = ("DELIVERED", "SHIPPED", "CONFIRMED", "CANCELLED", "PENDING")
        orders = [order(i, states[i % 5]) for i in range(1, 501)]
        validate_payments(generate_payments(orders), orders)

    def test_valid_unordered_retry_and_no_mutation(self):
        rows = [retry(), attempt(status="FAILED")]
        original = [row.copy() for row in rows]
        validate_payments(rows, [order()])
        self.assertEqual(original, rows)

    def test_equivalent_local_timestamps(self):
        zone = timezone(timedelta(hours=8))
        row = attempt(created_at=START.astimezone(zone), updated_at=END.astimezone(zone))
        validate_payments([row], [order()])

    def test_valid_cancelled_outcomes(self):
        rows = [attempt(1, "FAILED"), attempt(2, "REFUNDED", updated_at=END)]
        validate_payments(rows, [order(1, "CANCELLED"), order(2, "CANCELLED")])

    def test_pending_at_checkout(self):
        row = attempt(status="PENDING", updated_at=START)
        validate_payments([row], [order(status="PENDING", end=START)])

    def test_missing_or_extra_columns(self):
        row = attempt()
        del row["amount"]
        for invalid in (row, attempt(extra=True), None):
            with self.assertRaisesRegex(ValueError, "schema"):
                validate_payments([invalid], [order()])

    def test_duplicate_id(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            validate_payments([attempt(), attempt()], [order()])

    def test_invalid_ids(self):
        for key in ("pay00000101", "PAY00000103", "PAY00000101\n", None):
            with self.assertRaisesRegex(ValueError, "payment_id"):
                validate_payments([attempt(payment_id=key)], [order()])

    def test_order_id_embedded_in_payment(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_payments([attempt(payment_id="PAY00000201")], [order()])

    def test_unknown_order(self):
        with self.assertRaisesRegex(ValueError, "unknown order"):
            validate_payments([attempt(2)], [order()])

    def test_missing_coverage(self):
        for rows in ([], [attempt()]):
            with self.assertRaisesRegex(ValueError, "missing first"):
                validate_payments(rows, [order(), order(2)])

    def test_second_attempt_without_first(self):
        with self.assertRaisesRegex(ValueError, "missing first"):
            validate_payments([retry()], [order()])

    def test_invalid_financial_values(self):
        for amount in (None, 697.80, "697.80", Decimal("NaN"), Decimal("Infinity"),
                       Decimal("0"), Decimal("-1"), Decimal("697.801"), Decimal("697.81")):
            with self.assertRaisesRegex(ValueError, "amount"):
                validate_payments([attempt(amount=amount)], [order()])

    def test_offsetting_amount_errors(self):
        rows = [attempt(1, amount=Decimal("697.81")), attempt(2, amount=Decimal("697.79"))]
        refs = [order(), order(2)]
        self.assertEqual(sum(r["amount"] for r in rows), sum(o["order_value"] for o in refs))
        with self.assertRaisesRegex(ValueError, "basket"):
            validate_payments(rows, refs)

    def test_invalid_method_and_status(self):
        for row in (attempt(payment_method="CASH"), attempt(status="COMPLETE")):
            with self.assertRaisesRegex(ValueError, "invalid payment"):
                validate_payments([row], [order()])

    def test_invalid_chronology(self):
        for row in (
            attempt(created_at=START.replace(tzinfo=None)),
            attempt(updated_at=None),
            attempt(created_at=START - timedelta(seconds=1)),
            attempt(updated_at=END + timedelta(seconds=1)),
            attempt(updated_at=START - timedelta(seconds=1)),
            attempt(created_at=START + timedelta(seconds=2)),
        ):
            with self.assertRaises(ValueError):
                validate_payments([row], [order()])

    def test_forbidden_sequences(self):
        for state, rows in (
            ("DELIVERED", [attempt(status="FAILED")]),
            ("SHIPPED", [attempt(), retry()]),
            ("CONFIRMED", [attempt(status="REFUNDED")]),
            ("PENDING", [attempt()]),
            ("PENDING", [attempt(status="PENDING")]),
            ("CANCELLED", [attempt()]),
            ("CANCELLED", [attempt(status="FAILED"), retry()]),
        ):
            with self.assertRaises(ValueError):
                validate_payments(rows, [order(status=state)])

    def test_refund_timing(self):
        for end in (START, END):
            with self.assertRaisesRegex(ValueError, "refund"):
                validate_payments([attempt(status="REFUNDED", updated_at=START)],
                                  [order(status="CANCELLED", end=end)])

    def test_retry_must_follow_failure(self):
        for seconds in (9, 10):
            rows = [attempt(status="FAILED"), retry(created_at=START + timedelta(seconds=seconds))]
            with self.assertRaisesRegex(ValueError, "retry chronology"):
                validate_payments(rows, [order()])

    def test_valid_alternative_method_does_not_prove_seed_equality(self):
        validate_payments([attempt(payment_method="CARD")], [order()])
