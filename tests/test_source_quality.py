"""Route every dataset through the registered suites and exercise the new GX rules."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pandas as pd

from ingestion.quality import SUITE_SIZES
from ingestion.records import FIELDS
from validation import runner
from validation.expectations.source_tables import source_expectations


class TestSourceQualityRouting(TestCase):
    def test_all_six_suite_counts(self):
        self.assertEqual(set(SUITE_SIZES), set(FIELDS))
        for name, expected in SUITE_SIZES.items():
            with self.subTest(name=name):
                self.assertEqual(len(source_expectations(name)), expected)

    def test_empty_stored_dataset_keeps_schema(self):
        for name in ("customers", "customer_addresses", "products", "orders"):
            with self.subTest(name=name), patch.object(runner, "read_stored", return_value=[]) as read:
                frame, checks, label = runner._validation_input(None, name, "stored")
                read.assert_called_once_with(name)
                self.assertEqual(tuple(frame.columns), FIELDS[name])
                self.assertEqual(len(checks), SUITE_SIZES[name])
                self.assertEqual(label, f"{name}_stored")

    def test_preserves_decimal_and_unexpected_column(self):
        row = {"unit_price": Decimal("12.34"), "extra": 1}
        with patch.object(runner, "read_stored", return_value=[row]):
            frame, _, _ = runner._validation_input(None, "products", "stored")
        self.assertIn("extra", frame.columns)
        self.assertIsInstance(frame.at[0, "unit_price"], Decimal)


class TestSourceQualityGX(TestCase):
    def test_domain_errors_fail_with_data_docs(self):
        now = datetime(2026, 1, 1, tzinfo=UTC)
        cases = {
            "customers": ("CUST00001", "Amina", "invalid", now),
            "customer_addresses": ("ADDR00001", "CUST00001", "Kangar", "Perlis", "1000"),
            "products": ("PROD00001", "PEN-00001", "Pen", Decimal("-0.01"), True, now, now),
            "orders": ("ORD000001", "CUST00001", now, "UNKNOWN", now),
        }
        with TemporaryDirectory() as folder:
            for name, row in cases.items():
                with self.subTest(name=name):
                    result, docs = runner.validate_dataframe(
                        pd.DataFrame([row], columns=FIELDS[name]),
                        dataset=name, expectations=source_expectations(name),
                        output_dir=Path(folder),
                    )
                    self.assertTrue(docs.is_file())
                    self.assertFalse(result.success)
                    self.assertEqual(result.statistics["unsuccessful_expectations"], 1)
