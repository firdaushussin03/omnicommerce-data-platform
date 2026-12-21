"""Small deterministic tests. The live check is in scripts/verification."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock

from extract_payment_references import (
    SELECT_PAYMENT_REFERENCES,
    SNAPSHOT_CUTOFF,
    extract_payment_references,
    normalize_payment_references,
)


def reference(**changes):
    return {
        "order_id": "ORD000001",
        "order_status": "DELIVERED",
        "order_date": datetime(2026, 9, 1, 13, 30, 34, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 9, 8, 12, 10, 9, tzinfo=timezone.utc),
        "item_count": 3,
        "total_units": 3,
        "order_value": Decimal("697.80"),
        **changes,
    }


class TestPaymentReferences(TestCase):
    def test_ordering_and_exact_amount(self):
        rows = [reference(order_id="ORD000002"), reference()]
        result = normalize_payment_references(iter(rows))
        self.assertEqual(result, list(reversed(rows)))
        self.assertIsInstance(result[0]["order_value"], Decimal)
        self.assertEqual(rows[0]["order_id"], "ORD000002")

    def test_pending_zero_window_and_timezone_conversion(self):
        offset = timezone(timedelta(hours=8))
        when = datetime(2026, 12, 1, 7, 59, 59, tzinfo=offset)
        row = reference(order_status="PENDING", order_date=when, updated_at=when)
        actual = normalize_payment_references([row])[0]
        self.assertEqual(actual["updated_at"], SNAPSHOT_CUTOFF - timedelta(seconds=1))
        self.assertIs(actual["order_date"].tzinfo, timezone.utc)
        self.assertIs(row["order_date"].tzinfo, offset)

    def test_no_orders(self):
        with self.assertRaisesRegex(ValueError, "No orders"):
            normalize_payment_references([])

    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            normalize_payment_references([reference(), reference()])

    def test_invalid_references(self):
        for field, values in {
            "order_id": [None, "ORD1", "ord000001"],
            "order_status": [None, "PAID"],
            "order_date": [None, datetime(2026, 1, 1), SNAPSHOT_CUTOFF],
            "updated_at": [None, reference()["order_date"] - timedelta(seconds=1),
                           SNAPSHOT_CUTOFF, SNAPSHOT_CUTOFF + timedelta(seconds=1)],
            "item_count": [None, 0, -1, True],
            "total_units": [None, 2, True],
            "order_value": [None, 80.20, "80.20", Decimal("0"), Decimal("-1"),
                            Decimal("NaN"), Decimal("Infinity"), Decimal("1.005"),
                            Decimal("10000000000.00")],
        }.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        normalize_payment_references([reference(**{field: value})])

    def test_missing_basket(self):
        row = reference(item_count=None, total_units=None, order_value=None)
        with self.assertRaisesRegex(ValueError, "missing basket"):
            normalize_payment_references([row])

    def test_wrong_database_type(self):
        engine = SimpleNamespace(dialect=SimpleNamespace(name="mysql"))
        with self.assertRaisesRegex(ValueError, "PostgreSQL"):
            extract_payment_references(engine)

    def test_read_only_statements_in_order(self):
        engine = MagicMock()
        engine.dialect.name = "postgresql"
        connection = engine.begin.return_value.__enter__.return_value
        execute = connection.exec_driver_sql
        execute.return_value.mappings.return_value = [reference()]
        self.assertEqual(extract_payment_references(engine), [reference()])
        self.assertEqual([call.args[0] for call in execute.call_args_list], [
            "SET TRANSACTION READ ONLY",
            "SET LOCAL TIME ZONE 'UTC'",
            SELECT_PAYMENT_REFERENCES,
        ])
