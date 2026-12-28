"""The four migrated seed comparisons use real generators and small fixtures."""

from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from datetime import UTC, timedelta
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from ingestion.records import FIELDS
from reconciliation import run_reconciliation as cli, seed_sources as seeds
from reconciliation.configuration import load_dataset_config, validate_config
from reconciliation.engine import reconcile_seed


class TestSeedReconciliation(TestCase):
    def setUp(self):
        limits = patch.dict(seeds.BASELINES, customers=4, customer_addresses=5, products=3, orders=6)
        limits.start()
        self.addCleanup(limits.stop)
        self.rows = {"customers": [
            dict(row, created_at=row["created_at"].replace(tzinfo=None))
            for row in seeds.generate_customers(4)
        ]}
        self.calls = []

    @contextmanager
    def session(self, source, purpose):
        self.calls.append((source, purpose))

        def execute(sql, params=()):
            self.assertTrue(sql.startswith("SELECT "))
            table = sql.split(" FROM ")[1].split()[0].split(".")[-1]
            self.assertEqual(seeds.SOURCES[table], source)
            result = MagicMock()
            result.keys.return_value = FIELDS[table]
            result.mappings.return_value = deepcopy(self.rows.get(table, []))
            return result

        conn = MagicMock()
        conn.exec_driver_sql.side_effect = execute
        yield conn

    def sample(self, name):
        snapshot = seeds.extract_seed_snapshot(name, session=self.session)
        if name != "customers":
            self.rows[name] = deepcopy(snapshot.expected[::-1])
            snapshot = seeds.extract_seed_snapshot(name, session=self.session)
        return snapshot, load_dataset_config(cli.DATASET_CONFIGS[name])

    def test_all_six_contracts(self):
        self.assertEqual(set(cli.DATASET_CONFIGS), set(FIELDS))
        for name, path in cli.DATASET_CONFIGS.items():
            with self.subTest(name=name):
                config = load_dataset_config(path)
                self.assertEqual(config["dataset"], name)
                self.assertEqual(config["key_columns"], [FIELDS[name][0]])
                config["column_types"][FIELDS[name][0]] = "timestamp"
                with self.assertRaises(ValueError):
                    validate_config(config)

    def test_matching_sources_and_row_reordering(self):
        for name in seeds.BASELINES:
            with self.subTest(name=name):
                snapshot, config = self.sample(name)
                result = reconcile_seed(snapshot, config)
                self.assertEqual(result["status"], "PASS", result)
                self.assertEqual(result["not_run"], [])
                self.assertEqual(len(result["checks"]), 6)
        self.assertTrue(all(purpose == "ingest" for _, purpose in self.calls))
        self.assertEqual(self.calls[-2:], [("crm", "ingest"), ("ecommerce", "ingest")])

    def test_customer_utc_and_private_mismatch(self):
        snapshot, config = self.sample("customers")
        self.assertEqual(snapshot.actual[0]["created_at"].tzinfo, UTC)
        snapshot.actual[0]["email"] = "private@example.com"
        result = reconcile_seed(snapshot, config)
        self.assertEqual(result["status"], "FAIL")
        details = result["checks"]["column_equality"]["details"]
        self.assertEqual(details["changed_columns"]["email"], 1)
        self.assertNotIn("private@example.com", json.dumps(result))

    def test_address_ownership_checked_even_if_both_copies_agree(self):
        snapshot, config = self.sample("customer_addresses")
        snapshot.actual[0]["customer_id"] = "CUST99999"
        snapshot.expected[:] = deepcopy(snapshot.actual)
        checks = reconcile_seed(snapshot, config)["checks"]
        self.assertEqual(checks["column_equality"]["status"], "PASS")
        self.assertEqual(checks["stored_record_validation"]["status"], "FAIL")

    def test_order_before_registration(self):
        snapshot, config = self.sample("orders")
        order = snapshot.actual[0]
        customer = next(c for c in snapshot.customers if c["customer_id"] == order["customer_id"])
        order["order_date"] = customer["created_at"] - timedelta(seconds=1)
        checks = reconcile_seed(snapshot, config)["checks"]
        self.assertEqual(checks["stored_record_validation"]["status"], "FAIL")

    def test_one_sen(self):
        snapshot, config = self.sample("products")
        snapshot.actual[0]["unit_price"] += Decimal("0.01")
        details = reconcile_seed(snapshot, config)["checks"]["column_equality"]["details"]
        self.assertEqual(details["changed_columns"]["unit_price"], 1)

    def test_equal_counts_can_hide_replaced_key(self):
        snapshot, config = self.sample("orders")
        snapshot.actual[0]["order_id"] = "ORD999999"
        checks = reconcile_seed(snapshot, config)["checks"]
        self.assertEqual(checks["row_count"]["status"], "PASS")
        self.assertEqual(checks["key_coverage"]["status"], "FAIL")

    def test_duplicate_key_blocks_comparison(self):
        snapshot, config = self.sample("customers")
        snapshot.actual[1] = snapshot.actual[0]
        result = reconcile_seed(snapshot, config)
        self.assertEqual(result["status"], "FAIL")
        self.assertIn("column_equality", result["not_run"])

    def test_incomplete_parent_population(self):
        self.rows["customers"].pop()
        with self.assertRaises(ValueError):
            seeds.extract_seed_snapshot("orders", session=self.session)

    def test_equal_but_shrunken_baseline(self):
        snapshot, config = self.sample("products")
        snapshot.expected.pop()
        snapshot.actual[:] = deepcopy(snapshot.expected)
        checks = reconcile_seed(snapshot, config)["checks"]
        self.assertEqual(checks["initial_snapshot_controls"]["status"], "FAIL")

    def test_cli_reports_without_admin_fallback(self):
        snapshot, _ = self.sample("customers")
        with TemporaryDirectory() as folder, patch.object(cli, "development_engine") as admin:
            args = ["--dataset", "customers", "--output-dir", folder]
            with redirect_stdout(StringIO()), patch.object(
                seeds, "extract_seed_snapshot", return_value=snapshot
            ) as extract:
                self.assertEqual(cli.main(args), 0)
                snapshot.actual.pop()
                self.assertEqual(cli.main(args), 1)
                extract.side_effect = OSError("private database information")
                self.assertEqual(cli.main(args), 2)
            admin.assert_not_called()
            reports = [p.read_text() for p in Path(folder).glob("*.json")]
            self.assertEqual({json.loads(r)["status"] for r in reports}, {"PASS", "FAIL", "ERROR"})
            self.assertNotIn("private database information", "".join(reports))
