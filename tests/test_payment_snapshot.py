"""Snapshot orchestration tests. PostgreSQL behavior is tested separately."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase
from unittest.mock import MagicMock, patch

from reconciliation import payment_snapshot as snapshot


class TestPaymentSnapshot(TestCase):
    def setUp(self):
        start = datetime(2026, 3, 26, 12, 31, 55, tzinfo=timezone.utc)
        self.reference = dict(
            order_id="ORD000007", order_status="DELIVERED", order_date=start,
            updated_at=start + timedelta(days=1), item_count=1, total_units=1,
            order_value=Decimal("6.14"),
        )
        self.engine = MagicMock()
        self.engine.dialect.name = "postgresql"
        self.engine.execution_options.return_value.dialect.name = "postgresql"
        self.transaction = self.engine.execution_options.return_value.begin.return_value
        connection = self.transaction.__enter__.return_value
        connection.execute.return_value.one.return_value = (
            "omnicommerce_ecommerce_test", "ecommerce_test_user",
        )
        self.execute = connection.exec_driver_sql
        self.data = {
            snapshot.SELECT_PAYMENT_REFERENCES: [self.reference],
            snapshot.SELECT_STORED_PAYMENTS: [],
            snapshot.SELECT_ORDER_PAYMENT_TOTALS: [],
        }

        def execute(sql):
            result = MagicMock()
            result.mappings.return_value = self.data.get(sql, [])
            return result

        self.execute.side_effect = execute

    def test_empty_actual_preserved(self):
        result = snapshot.extract_payment_snapshot(self.engine)
        self.assertEqual(result.actual_payments, [])
        self.assertEqual(result.actual_order_totals, [])
        self.assertEqual([p["payment_status"] for p in result.expected_payments],
                         ["FAILED", "PAID"])

    def test_one_read_only_snapshot(self):
        snapshot.extract_payment_snapshot(self.engine)
        self.engine.execution_options.assert_called_once_with(isolation_level="REPEATABLE READ")
        self.assertEqual([c.args[0] for c in self.execute.call_args_list], [
            snapshot.SELECT_PAYMENT_REFERENCES,
            snapshot.SELECT_STORED_PAYMENTS,
            snapshot.SELECT_ORDER_PAYMENT_TOTALS,
        ])

    def test_wrong_database_identity(self):
        connection = self.transaction.__enter__.return_value
        connection.execute.return_value.one.return_value = ("other", "other_user")
        with self.assertRaisesRegex(RuntimeError, "Unexpected database identity"):
            snapshot.extract_payment_snapshot(self.engine)
        self.execute.assert_not_called()

    def test_generation_after_release_and_custom_seed(self):
        def generate(refs, seed):
            self.transaction.__exit__.assert_called_once()
            self.assertEqual(refs, [self.reference])
            self.assertEqual(seed, 81)
            return []
        with patch.object(snapshot, "generate_payments", side_effect=generate) as mock:
            snapshot.extract_payment_snapshot(self.engine, seed=81)
            mock.assert_called_once()

    def test_unexpected_actual_unchanged(self):
        bad = {"payment_id": "unexpected", "amount": Decimal("6.15")}
        self.data[snapshot.SELECT_STORED_PAYMENTS] = [bad]
        result = snapshot.extract_payment_snapshot(self.engine)
        self.assertEqual(result.actual_payments, [bad])

    def test_missing_parents(self):
        self.data[snapshot.SELECT_PAYMENT_REFERENCES] = []
        with self.assertRaisesRegex(ValueError, "No orders"):
            snapshot.extract_payment_snapshot(self.engine)

    def test_wrong_dialect(self):
        self.engine.dialect.name = "mysql"
        with self.assertRaisesRegex(ValueError, "PostgreSQL"):
            snapshot.extract_payment_snapshot(self.engine)
        self.engine.execution_options.assert_not_called()

    def test_bad_seed(self):
        with self.assertRaises(TypeError):
            snapshot.extract_payment_snapshot(self.engine, seed=True)
        self.engine.execution_options.assert_not_called()

    def test_database_error_is_not_empty_data(self):
        self.execute.side_effect = RuntimeError("read failed")
        with self.assertRaisesRegex(RuntimeError, "read failed"):
            snapshot.extract_payment_snapshot(self.engine)
