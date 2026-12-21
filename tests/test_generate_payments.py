"""Deterministic unit tests for payment generation, also collected by pytest."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase

from generate_payments import generate_payments


START = datetime(2026, 9, 1, 13, 30, 34, tzinfo=timezone.utc)


def reference(number=1, status="DELIVERED", seconds=3600, **overrides):
    return {
        "order_id": f"ORD{number:06d}",
        "order_status": status,
        "order_date": START,
        "updated_at": START + timedelta(seconds=seconds),
        "item_count": 3,
        "total_units": 3,
        "order_value": Decimal("697.80"),
        **overrides,
    }


class TestGeneratePayments(TestCase):
    def test_first_order_seed_42(self):
        order = reference(updated_at=datetime(2026, 9, 8, 12, 10, 9, tzinfo=timezone.utc))
        self.assertEqual(generate_payments([order]), [{
            "payment_id": "PAY00000101",
            "order_id": "ORD000001",
            "amount": Decimal("697.80"),
            "payment_method": "EWALLET",
            "payment_status": "PAID",
            "created_at": START,
            "updated_at": START + timedelta(seconds=34),
        }])

    def test_paid_order_statuses(self):
        for status in ("CONFIRMED", "SHIPPED", "DELIVERED"):
            with self.subTest(status=status):
                rows = generate_payments([reference(status=status)])
                self.assertEqual(rows[-1]["payment_status"], "PAID")
                self.assertEqual(sum(r["payment_status"] == "PAID" for r in rows), 1)

    def test_retry_only_counts_paid_once(self):
        ref = reference(7, order_value=Decimal("6.14"))
        failed, paid = generate_payments([ref])
        self.assertEqual(failed["payment_id"], "PAY00000701")
        self.assertEqual(paid["payment_id"], "PAY00000702")
        self.assertEqual(failed["payment_status"], "FAILED")
        self.assertEqual(paid["payment_status"], "PAID")
        self.assertLess(failed["updated_at"], paid["created_at"])
        self.assertEqual(failed["amount"] + paid["amount"], Decimal("12.28"))
        self.assertEqual(paid["amount"], Decimal("6.14"))

    def test_short_windows(self):
        for seconds in range(4):
            with self.subTest(seconds=seconds):
                ref = reference(7, seconds=seconds)
                rows = generate_payments([ref])
                self.assertEqual(len(rows), 2 if seconds == 3 else 1)
                self.assertEqual(rows[-1]["payment_status"], "PAID")
                self.assertLessEqual(rows[-1]["updated_at"], ref["updated_at"])
                if seconds == 3:
                    self.assertLess(rows[0]["updated_at"], rows[1]["created_at"])

    def test_pending_at_creation(self):
        for seconds in (0, 600):
            with self.subTest(seconds=seconds):
                row, = generate_payments([reference(7, "PENDING", seconds)])
                self.assertEqual(row["payment_status"], "PENDING")
                self.assertEqual(row["created_at"], START)
                self.assertEqual(row["updated_at"], START)

    def test_cancelled_failed(self):
        row, = generate_payments([reference(8, "CANCELLED")])
        self.assertEqual(row["payment_status"], "FAILED")

    def test_cancelled_refund(self):
        ref = reference(7, "CANCELLED")
        row, = generate_payments([ref])
        self.assertEqual(row["payment_status"], "REFUNDED")
        self.assertEqual(row["amount"], ref["order_value"])
        self.assertEqual(row["created_at"], START)
        self.assertEqual(row["updated_at"], ref["updated_at"])

    def test_cancelled_no_time_for_refund(self):
        row, = generate_payments([reference(7, "CANCELLED", 0)])
        self.assertEqual(row["payment_status"], "FAILED")
        self.assertEqual(row["updated_at"], START)

    def test_reproducible_when_reordered_or_expanded(self):
        small = [reference(7), reference(1)]
        original = [r.copy() for r in small]
        expected = generate_payments(small)
        self.assertEqual(expected, generate_payments(reversed(small), seed=42))
        larger = generate_payments([reference(2), *small, reference(10)])
        ids = {r["order_id"] for r in small}
        self.assertEqual(expected, [r for r in larger if r["order_id"] in ids])
        self.assertEqual(small, original)

    def test_seed_changes_results(self):
        refs = [reference(i) for i in range(1, 21)]
        alternate = generate_payments(refs, seed=123)
        self.assertNotEqual(generate_payments(refs), alternate)
        self.assertEqual(alternate, generate_payments(refs, seed=123))

    def test_large_sample_constraints(self):
        statuses = ("CONFIRMED", "SHIPPED", "DELIVERED", "CANCELLED", "PENDING")
        refs = [reference(i, statuses[i % 5], i % 750) for i in range(1, 1501)]
        index = {r["order_id"]: r for r in refs}
        rows = generate_payments(refs)
        self.assertEqual(len({r["payment_id"] for r in rows}), len(rows))
        self.assertEqual({r["order_id"] for r in rows}, set(index))
        self.assertEqual({r["payment_method"] for r in rows}, {"CARD", "FPX", "EWALLET"})
        for row in rows:
            ref = index[row["order_id"]]
            self.assertRegex(row["payment_id"], r"^PAY[0-9]{6}0[12]$")
            self.assertIsInstance(row["amount"], Decimal)
            self.assertEqual(row["amount"], ref["order_value"])
            self.assertLessEqual(ref["order_date"], row["created_at"])
            self.assertLessEqual(row["created_at"], row["updated_at"])
            self.assertLessEqual(row["updated_at"], ref["updated_at"])

    def test_timezone_and_last_instant(self):
        local = timezone(timedelta(hours=8))
        end = datetime(2026, 12, 1, 7, 59, 59, tzinfo=local)
        ref = reference(7, order_date=end - timedelta(seconds=3), updated_at=end)
        failed, paid = generate_payments([ref])
        self.assertIs(failed["created_at"].tzinfo, timezone.utc)
        self.assertEqual(paid["updated_at"], end)

    def test_decimal_and_extreme_values(self):
        for amount in (Decimal("0.01"), Decimal("9999999999.99")):
            with self.subTest(amount=amount):
                row, = generate_payments([reference(order_value=amount)])
                self.assertEqual(row["amount"], amount)
                self.assertIsInstance(row["amount"], Decimal)

    def test_invalid_seed(self):
        for seed in (True, "42", 42.0, None):
            with self.subTest(seed=seed):
                with self.assertRaises(TypeError):
                    generate_payments([reference()], seed=seed)

    def test_reject_bad_inputs_through_shared_normalizer(self):
        for rows in (
            [],
            [reference(), reference()],
            [reference(status="PAID")],
            [reference(seconds=-1)],
            [reference(order_value=1.23)],
            [reference(order_value=Decimal("1.004"))],
            [reference(order_value=Decimal("0.00"))],
        ):
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError):
                    generate_payments(rows)
