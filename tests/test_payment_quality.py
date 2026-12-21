"""Run the real GX suite against small in-memory payment batches."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase

import pandas as pd

from validate_payments import validate_payments
from validation.expectations.payments import check_payment_frame


START = datetime(2026, 3, 26, 12, 31, 55, tzinfo=timezone.utc)


def payments():
    first = {
        "payment_id": "PAY00000701",
        "order_id": "ORD000007",
        "amount": Decimal("6.14"),
        "payment_method": "EWALLET",
        "payment_status": "FAILED",
        "created_at": START,
        "updated_at": START + timedelta(seconds=7),
    }
    second = {
        **first,
        "payment_id": "PAY00000702",
        "payment_method": "FPX",
        "payment_status": "PAID",
        "created_at": START + timedelta(seconds=541),
        "updated_at": START + timedelta(seconds=648),
    }
    return [first, second]


class TestPaymentQuality(TestCase):
    def test_retry_is_valid(self):
        result = check_payment_frame(pd.DataFrame(payments()))
        self.assertTrue(result.success)
        self.assertEqual(result.statistics["successful_expectations"], 15)

    def test_duplicate_zero_and_invalid_categories(self):
        frame = pd.DataFrame(payments())
        frame.loc[1, "payment_id"] = "PAY00000701"
        frame.loc[1, "amount"] = Decimal("0.00")
        frame.loc[1, "payment_method"] = "CASH"
        frame.loc[1, "payment_status"] = "UNKNOWN"
        result = check_payment_frame(frame)
        self.assertFalse(result.success)
        self.assertEqual(result.statistics["unsuccessful_expectations"], 4)

    def test_extra_column(self):
        frame = pd.DataFrame(payments()).assign(extra=1)
        self.assertFalse(check_payment_frame(frame).success)

    def test_empty_frame(self):
        self.assertFalse(check_payment_frame(pd.DataFrame(payments()).iloc[:0]).success)

    def test_quality_can_pass_with_wrong_basket(self):
        rows = payments()
        rows[1]["amount"] = Decimal("6.15")
        self.assertTrue(check_payment_frame(pd.DataFrame(rows)).success)
        order = {
            "order_id": "ORD000007", "order_status": "DELIVERED",
            "item_count": 1, "total_units": 1, "order_value": Decimal("6.14"),
            "order_date": START, "updated_at": START + timedelta(hours=1),
        }
        with self.assertRaisesRegex(ValueError, "basket"):
            validate_payments(rows, [order])
