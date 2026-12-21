"""Shared CLI routing, read-only payment access and native GX Data Docs."""

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from validation import runner


def reference():
    created = datetime(2026, 9, 1, 13, 30, 34, tzinfo=timezone.utc)
    return {
        "order_id": "ORD000001",
        "order_status": "DELIVERED",
        "order_date": created,
        "updated_at": created + timedelta(hours=48),
        "item_count": 3,
        "total_units": 3,
        "order_value": Decimal("697.80"),
    }


class TestRunnerRouting(TestCase):
    def test_order_items_still_default_to_stored(self):
        with patch.object(runner, "extract_order_items_for_quality", return_value=[]) as read:
            frame, checks, name = runner._validation_input("engine", "order_items", "stored")
        read.assert_called_once_with("engine")
        self.assertEqual(name, "order_items")
        self.assertEqual(len(checks), 10)
        self.assertEqual(list(frame.columns), list(runner.ORDER_ITEM_COLUMNS))

    def test_generated_does_not_read_payments(self):
        with (
            patch.object(runner, "extract_payment_references", return_value=[reference()]),
            patch.object(runner, "extract_payments_for_quality") as stored,
        ):
            frame, checks, name = runner._validation_input("engine", "payments", "generated")
        stored.assert_not_called()
        self.assertEqual(name, "payments_generated")
        self.assertEqual(len(checks), 15)
        self.assertEqual(frame.loc[0, "payment_id"], "PAY00000101")
        self.assertIsInstance(frame.loc[0, "amount"], Decimal)

    def test_stored_reads_raw_rows_in_read_only_utc_transaction(self):
        engine = MagicMock()
        engine.dialect.name = "postgresql"
        execute = engine.begin.return_value.__enter__.return_value.exec_driver_sql
        # A bad amount must reach GX unchanged.
        raw = {"payment_id": "PAY00000101", "amount": Decimal("-0.01")}
        execute.return_value.mappings.return_value = [raw]
        rows = runner.extract_payments_for_quality(engine)
        statements = [c.args[0].strip() for c in execute.call_args_list]
        self.assertEqual(len(statements), 3)
        self.assertEqual(statements[0], "SET TRANSACTION READ ONLY")
        self.assertEqual(statements[1], "SET LOCAL TIME ZONE 'UTC'")
        self.assertIn("FROM public.payments", statements[2])
        self.assertEqual(rows, [raw])

    def test_wrong_database_rejected(self):
        engine = MagicMock()
        engine.dialect.name = "mysql"
        with self.assertRaisesRegex(ValueError, "PostgreSQL"):
            runner.extract_payments_for_quality(engine)
        engine.begin.assert_not_called()

    def test_empty_stored_does_not_fall_back_to_generated(self):
        result = SimpleNamespace(success=False, statistics={}, results=[])
        output = StringIO()
        with (
            patch.object(runner, "development_engine"),
            patch.object(runner, "extract_payments_for_quality", return_value=[]) as read,
            patch.object(runner, "generate_payments") as generate,
            patch.object(runner, "validate_dataframe", return_value=(result, "index.html")) as gx,
            redirect_stdout(output),
        ):
            code = runner.main(["--dataset", "payments"])
        read.assert_called_once()
        generate.assert_not_called()
        self.assertEqual(code, 1)
        self.assertIn("Source: stored", output.getvalue())
        self.assertEqual(gx.call_args.kwargs["dataset"], "payments_stored")
        frame = gx.call_args.args[0]
        self.assertTrue(frame.empty)
        self.assertEqual(list(frame.columns), list(runner.PAYMENT_COLUMNS))

    def test_unsupported_combination_rejected_before_connection(self):
        with (
            patch.object(runner, "development_engine") as connect,
            redirect_stderr(StringIO()),
            self.assertRaises(SystemExit) as error,
        ):
            runner.main(["--dataset", "order_items", "--source", "generated"])
        self.assertEqual(error.exception.code, 2)
        connect.assert_not_called()

    def test_source_error_returns_two_without_printing_credentials(self):
        stderr = StringIO()
        with (
            patch.object(runner, "development_engine", side_effect=RuntimeError("secret")),
            redirect_stderr(stderr),
        ):
            code = runner.main(["--dataset", "payments"])
        self.assertEqual(code, 2)
        self.assertNotIn("secret", stderr.getvalue())

    def test_generated_success_and_output_location(self):
        result = SimpleNamespace(success=True, statistics={}, results=[])
        output = StringIO()
        with (
            patch.object(runner, "development_engine"),
            patch.object(runner, "extract_payment_references", return_value=[reference()]),
            patch.object(runner, "validate_dataframe", return_value=(result, "index.html")) as gx,
            redirect_stdout(output),
        ):
            code = runner.main([
                "--dataset", "payments", "--source", "generated", "--output-dir", "custom",
            ])
        self.assertEqual(code, 0)
        self.assertIn("Source: generated", output.getvalue())
        self.assertEqual(gx.call_args.kwargs["output_dir"], Path("custom"))
        self.assertEqual(gx.call_args.kwargs["dataset"], "payments_generated")


class TestPaymentDataDocs(TestCase):
    """Use real GX with a temporary directory. Only database access is replaced."""

    def test_generated_pass_and_empty_stored_failure_both_build_docs(self):
        with (
            TemporaryDirectory() as directory,
            patch.object(runner, "development_engine"),
            patch.object(runner, "extract_payment_references", return_value=[reference()]),
            patch.object(runner, "extract_payments_for_quality", return_value=[]),
        ):
            for source, code in (("generated", 0), ("stored", 1)):
                with self.subTest(source=source), redirect_stdout(StringIO()) as output:
                    actual = runner.main([
                        "--dataset", "payments", "--source", source, "--output-dir", directory,
                    ])
                    self.assertEqual(actual, code)
                    self.assertIn("evaluated_expectations: 15", output.getvalue())
                    indexes = list(Path(directory).glob(
                        f"payments_{source}-*/gx/uncommitted/data_docs/local_site/index.html"
                    ))
                    self.assertEqual(len(indexes), 1)
                    self.assertGreater(indexes[0].stat().st_size, 0)
