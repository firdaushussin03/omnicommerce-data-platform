"""Exercise the shared engine and actual JSON writer without a database."""

import json
from contextlib import nullcontext, redirect_stdout
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from reconciliation import payment_rules, run_reconciliation as cli
from reconciliation.configuration import load_dataset_config, validate_config
from reconciliation.engine import EXTRACTORS, reconcile_payments
from reconciliation.payment_snapshot import PaymentSnapshot


BASELINE = {
    "parent_orders": 2, "covered_orders": 2, "attempts": 3,
    "statuses": {
        "FAILED": {"count": 1, "amount": Decimal("6.14")},
        "PAID": {"count": 1, "amount": Decimal("6.14")},
        "REFUNDED": {"count": 1, "amount": Decimal("3.50")},
    },
}


def example():
    start = datetime(2026, 3, 26, 12, 31, 55, tzinfo=timezone.utc)
    end = start + timedelta(hours=2)
    order = dict(order_id="ORD000007", order_status="DELIVERED",
                 order_date=start, updated_at=end, item_count=1,
                 total_units=1, order_value=Decimal("6.14"))
    cancelled = dict(order, order_id="ORD000014", order_status="CANCELLED",
                     order_value=Decimal("3.50"))
    failed = dict(payment_id="PAY00000701", order_id="ORD000007",
                  amount=Decimal("6.14"), payment_method="EWALLET",
                  payment_status="FAILED", created_at=start,
                  updated_at=start + timedelta(seconds=7))
    paid = dict(failed, payment_id="PAY00000702", payment_status="PAID",
                payment_method="FPX", created_at=start + timedelta(seconds=541),
                updated_at=start + timedelta(seconds=648))
    refund = dict(failed, payment_id="PAY00001401", order_id="ORD000014",
                  payment_status="REFUNDED", amount=Decimal("3.50"), updated_at=end)
    rows = [failed, paid, refund]
    totals = [
        dict(order_id="ORD000007", attempt_count=2, paid_count=1,
             attempted_value=Decimal("12.28"), gross_captured=Decimal("6.14"),
             refunded_value=Decimal("0.00"), net_paid=Decimal("6.14")),
        dict(order_id="ORD000014", attempt_count=1, paid_count=0,
             attempted_value=Decimal("3.50"), gross_captured=Decimal("3.50"),
             refunded_value=Decimal("3.50"), net_paid=Decimal("0.00")),
    ]
    return PaymentSnapshot([order, cancelled], rows, [r.copy() for r in rows], totals)


class TestPaymentReconciliation(TestCase):
    def setUp(self):
        self.config = load_dataset_config(cli.DATASET_CONFIGS["payments"])
        self.snapshot = example()
        self.rows = self.snapshot.actual_payments
        self.sql = self.snapshot.actual_order_totals

    def run_checks(self):
        with patch.object(payment_rules, "INITIAL_PAYMENT_CONTROLS", BASELINE):
            return reconcile_payments(self.snapshot, self.config)

    def test_matching_retry_and_refund(self):
        self.rows.reverse()
        result = self.run_checks()
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["not_run"], [])
        self.assertEqual(len(result["checks"]), 9)
        cash = result["checks"]["financial_totals"]["details"]["actual"]
        self.assertEqual(cash, {
            "attempted_value": Decimal("15.78"),
            "gross_captured": Decimal("9.64"),
            "refunded_value": Decimal("3.50"),
            "net_paid": Decimal("6.14"),
        })

    def test_before_load(self):
        self.rows.clear()
        self.sql.clear()
        result = self.run_checks()
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["not_run"], [])
        checks = result["checks"]
        self.assertEqual(checks["key_coverage"]["details"]["missing"], 3)
        self.assertEqual(checks["column_equality"]["details"]["compared"], 0)
        self.assertEqual(checks["order_level_totals"]["details"]["missing"], 2)
        self.assertEqual(checks["stored_payment_validation"]["status"], "FAIL")
        self.assertEqual(checks["financial_totals"]["details"]["net_paid_difference"],
                         Decimal("6.14"))

    def test_missing_and_unexpected_with_equal_count(self):
        self.rows[0]["payment_id"] = "PAY00000901"
        checks = self.run_checks()["checks"]
        self.assertEqual(checks["row_count"]["status"], "PASS")
        details = checks["key_coverage"]["details"]
        self.assertEqual((details["missing"], details["unexpected"]), (1, 1))

    def test_changed_valid_method_with_identical_finances(self):
        self.rows[1]["payment_method"] = "CARD"
        checks = self.run_checks()["checks"]
        self.assertEqual(checks["stored_payment_validation"]["status"], "PASS")
        self.assertEqual(checks["financial_totals"]["status"], "PASS")
        self.assertEqual(checks["column_equality"]["status"], "FAIL")
        self.assertEqual(checks["column_equality"]["details"]["modified_sample"], [
            {"payment_id": "PAY00000702", "changed_columns": ["payment_method"]}
        ])

    def test_one_sen(self):
        self.rows[1]["amount"] += Decimal("0.01")
        for field in ("net_paid", "gross_captured", "attempted_value"):
            self.sql[0][field] += Decimal("0.01")
        checks = self.run_checks()["checks"]
        for name in ("column_equality", "order_level_totals", "status_totals",
                     "financial_totals", "initial_snapshot_controls", "stored_payment_validation"):
            self.assertEqual(checks[name]["status"], "FAIL")
        self.assertEqual(checks["financial_totals"]["details"]["net_paid_difference"],
                         Decimal("-0.01"))

    def test_sql_aggregation_error_only(self):
        self.sql[0]["net_paid"] *= 2
        checks = self.run_checks()["checks"]
        self.assertEqual(checks["column_equality"]["status"], "PASS")
        self.assertEqual(checks["order_level_totals"]["status"], "FAIL")

    def test_duplicate_key_stops_unsafe_comparisons(self):
        self.rows.append(self.rows[0].copy())
        result = self.run_checks()
        self.assertEqual(result["checks"]["input_contract"]["status"], "FAIL")
        self.assertIn("financial_totals", result["not_run"])

    def test_invalid_types_and_nulls(self):
        for field, value in (("amount", 6.14), ("payment_id", None),
                             ("updated_at", datetime(2026, 4, 1))):
            with self.subTest(field=field):
                self.snapshot = example()
                self.snapshot.actual_payments[0][field] = value
                result = self.run_checks()
                self.assertEqual(result["checks"]["input_contract"]["status"], "FAIL")

    def test_reject_contract_changes(self):
        for field, value in (
            ("actual_source", "ecommerce_order_items"),
            ("checks", ["row_count"]),
            ("nullable_columns", ["payment_method"]),
            ("column_types", dict(self.config["column_types"], amount="integer")),
            ("business_rules", ["initial_snapshot_controls"]),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_config({**self.config, field: value})

    def test_small_fixture_must_fail_real_baseline(self):
        result = reconcile_payments(self.snapshot, self.config)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["checks"]["initial_snapshot_controls"]["status"], "FAIL")

    def test_cli_reports_and_exit_codes(self):
        sources = ("generated_payments", "ecommerce_payments")
        with (
            TemporaryDirectory() as folder,
            patch.object(cli, "development_engine", side_effect=lambda: nullcontext(object())),
            patch.object(payment_rules, "INITIAL_PAYMENT_CONTROLS", BASELINE),
            patch.dict(EXTRACTORS, {sources: lambda engine: self.snapshot}),
            redirect_stdout(StringIO()),
        ):
            for expected_code, status in [(0, "PASS"), (1, "FAIL"), (2, "ERROR")]:
                if expected_code == 1:
                    self.rows.clear()
                    self.sql.clear()
                if expected_code == 2:
                    def fail(engine):
                        raise ConnectionError("private diagnostic")
                    EXTRACTORS[sources] = fail
                destination = Path(folder) / status
                code = cli.main(["--dataset", "payments", "--output-dir", str(destination)])
                self.assertEqual(code, expected_code)
                report_file, = destination.glob("*.json")
                report = json.loads(report_file.read_text(encoding="utf-8"))
                self.assertEqual(report["dataset"], "payments")
                self.assertEqual(report["status"], status)
                if code == 2:
                    self.assertNotIn("private diagnostic", str(report))
                    self.assertEqual(len(report["not_run"]), 9)
                else:
                    money = report["checks"]["financial_totals"]["details"]
                    self.assertEqual(money["expected"]["net_paid"], "6.14")
                    self.assertEqual(money["actual"]["net_paid"], "0.00" if code else "6.14")
