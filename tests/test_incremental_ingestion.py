"""Filesystem and checkpoint tests. SQLite also stands in for source SELECTs here."""

from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ingestion.checkpoints import initialize, latest, transaction
from ingestion.incremental import run_incremental, verify_delta, verify_history
from ingestion.quality import SUITE_SIZES
from ingestion.records import CheckFailed, FIELDS
from ingestion.snapshot import manifest_path, run_full
import test_full_ingestion as full


class Rows:
    def __init__(self, cursor):
        self.names = [item[0] for item in cursor.description]
        self.rows = cursor.fetchall()

    def keys(self):
        return self.names

    def mappings(self):
        return (dict(zip(self.names, item)) for item in self.rows)

    def first(self):
        return self.rows[0] if self.rows else None

    def one(self):
        count, unique, *amounts = self.rows[0]
        # The small test database uses SQLite SUM. Real PostgreSQL returns Decimal.
        return (count, unique, *(Decimal(format(x, ".2f")) for x in amounts))

    def scalar_one(self):
        return self.rows[0][0]


def local(value):
    if isinstance(value, datetime):
        return value.isoformat(timespec="microseconds")
    if isinstance(value, Decimal):
        return str(value)
    return value


class LocalSource:
    def __init__(self, data):
        self.conn = sqlite3.connect(":memory:")
        for table in ("orders", "payments"):
            self.conn.execute(f"CREATE TABLE {table} ({', '.join(FIELDS[table])})")
            for row in data[table]:
                params = tuple(map(local, row.values()))
                marks = ",".join("?" for _ in params)
                self.conn.execute(f"INSERT INTO {table} VALUES ({marks})", params)

    def exec_driver_sql(self, sql, params=()):
        statement = sql.replace("public.", "").replace("%s", "?")
        result = Rows(self.conn.execute(statement, tuple(map(local, params))))
        for i, row in enumerate(result.rows):
            values = list(row)
            for index, name in enumerate(result.names):
                if name in {"created_at", "updated_at", "order_date"}:
                    values[index] = datetime.fromisoformat(row[index])
                if name == "amount":
                    values[index] = Decimal(row[index])
            result.rows[i] = tuple(values)
        return result


def approved(path, table, reports):
    return [{"rows": len(path.read_bytes().splitlines()), "passed": SUITE_SIZES[table], "docs": "fixture"}]


class TestIncremental(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.raw = Path(temp.name) / "raw"
        self.data = full.sample()
        self.time = self.data["orders"][0]["updated_at"]
        run_full("base", raw=self.raw, session=self.baseline, quality=full.quality)
        self.initial = initialize(self.raw, "base")

    @contextmanager
    def baseline(self, source, purpose):
        yield full.FakeConnection(self.data)

    @contextmanager
    def session(self, source, purpose):
        self.assertEqual((source, purpose), ("ecommerce", "ingest"))
        db = LocalSource(self.data)
        try:
            yield db
        finally:
            db.conn.close()

    def execute(self, name="delta", hours=24, quality=approved, size=1):
        return run_incremental(name, size, hours, raw=self.raw, session=self.session,
                               reports=self.raw.parent / "gx", quality=quality)

    def head(self):
        with transaction(self.raw) as db:
            return latest(db)

    def test_bootstrap_preserves_tie_breaker(self):
        self.assertEqual(self.initial["datasets"]["payments"]["after"][1], "PAY00000702")
        self.assertEqual(self.initial, verify_history(self.raw))

    def test_initialize_cannot_reset(self):
        self.execute()
        with self.assertRaises(CheckFailed):
            initialize(self.raw, "base")
        self.assertEqual(self.head()["run_id"], "delta")

    def test_no_change_reads_overlap(self):
        report = self.execute(quality=lambda *args: self.fail("Empty delta ran GX"))
        payments = report["datasets"]["payments"]
        self.assertEqual(payments["pages"], 2)
        self.assertEqual(payments["unchanged"], 2)
        self.assertEqual(payments["bytes"], 0)
        self.assertEqual(payments["before"], payments["after"])
        self.assertEqual(report, verify_history(self.raw))

    def test_new_and_updated_then_no_duplicate_output(self):
        orders = self.data["orders"]
        orders.append(dict(orders[0], order_id="ORD000008"))
        self.data["payments"][1].update(payment_status="REFUNDED",
                                        updated_at=self.time + timedelta(hours=2))
        result = self.execute()["datasets"]
        self.assertEqual(result["orders"]["new"], 1)
        self.assertEqual(result["payments"]["updated"], 1)
        self.assertEqual(result["payments"]["delta_controls"]["net_paid_rm"], "0.00")
        repeat = self.execute("second")
        self.assertTrue(all(not v["compared"] for v in repeat["datasets"].values()))
        self.assertEqual(repeat, verify_history(self.raw))

    def test_same_timestamp_lower_key_at_boundary(self):
        orders = self.data["orders"]
        orders.append(dict(orders[0], order_id="ORD000001"))
        result = self.execute(hours=0)["datasets"]["orders"]
        self.assertEqual(result["new"], 1)
        self.assertEqual(result["after"], result["before"])

    def test_same_timestamp_changed_fields(self):
        self.data["orders"][0]["order_status"] = "CANCELLED"
        self.assertEqual(self.execute()["datasets"]["orders"]["updated"], 1)

    def test_late_insert_at_lookback_edge(self):
        rows = self.data["orders"]
        rows.append(dict(rows[0], order_id="ORD000003", updated_at=self.time - timedelta(days=1)))
        result = self.execute()["datasets"]["orders"]
        self.assertEqual(result["new"], 1)
        self.assertEqual(result["after"], result["before"])

    def test_older_insert_fails_population_guard_then_wider_retry(self):
        rows = self.data["orders"]
        rows.append(dict(rows[0], order_id="ORD000003", updated_at=self.time - timedelta(days=2)))
        with self.assertRaises(CheckFailed):
            self.execute()
        self.assertEqual(self.head(), self.initial)
        self.assertEqual(self.execute("retry", hours=72)["datasets"]["orders"]["new"], 1)

    def test_delete_detected_by_population_guard(self):
        self.data["payments"].pop(0)
        with self.assertRaises(CheckFailed):
            self.execute()
        self.assertEqual(self.head(), self.initial)

    def test_backwards_timestamp_blocks_both(self):
        self.data["payments"][0]["updated_at"] -= timedelta(hours=1)
        with self.assertRaises(CheckFailed):
            self.execute()
        self.assertEqual(self.head(), self.initial)

    def test_verify_pre_refactor_incremental_report(self):
        self.data["orders"][0]["updated_at"] += timedelta(hours=1)
        report = self.execute()
        self.assertEqual(report["datasets"]["orders"].pop("gx")[0]["passed"], 9)
        with self.assertRaises(CheckFailed):
            verify_delta(self.raw, report)
        report["version"] = 1
        verify_delta(self.raw, report)

    def test_order_gx_failure_preserves_both_checkpoints(self):
        self.data["orders"][0]["updated_at"] += timedelta(hours=1)
        self.data["payments"][1]["updated_at"] += timedelta(hours=1)
        with self.assertRaisesRegex(CheckFailed, "orders"):
            self.execute(quality=lambda *args: [])
        self.assertEqual(self.head(), self.initial)

    def test_gx_failure_rolls_back_both_then_retry(self):
        self.data["orders"][0]["updated_at"] += timedelta(hours=1)
        self.data["payments"][1]["updated_at"] += timedelta(hours=1)
        with self.assertRaises(CheckFailed):
            self.execute(quality=lambda p, t, r: [] if t == "payments" else approved(p, t, r))
        self.assertEqual(self.head(), self.initial)
        self.assertEqual(json.loads(manifest_path(self.raw, "delta").read_text())["status"], "FAIL")
        self.assertTrue(all(x["updated"] == 1 for x in self.execute("retry")["datasets"].values()))

    def test_error_never_advances(self):
        with patch("ingestion.incremental.publish", side_effect=OSError("fixture")):
            with self.assertRaises(OSError):
                self.execute()
        self.assertEqual(self.head(), self.initial)
        self.assertEqual(json.loads(manifest_path(self.raw, "delta").read_text())["status"], "ERROR")

    def test_export_interruption_is_recoverable(self):
        with patch("ingestion.incremental.export_committed", side_effect=OSError("fixture")):
            with self.assertRaises(OSError):
                self.execute()
        self.assertEqual(self.head()["run_id"], "delta")
        path = manifest_path(self.raw, "delta")
        self.assertEqual(json.loads(path.read_text())["status"], "RUNNING")
        self.assertEqual(verify_history(self.raw), json.loads(path.read_text()))

    def test_duplicate_id(self):
        self.execute()
        with self.assertRaises(FileExistsError):
            self.execute()

    def test_corrupted_file(self):
        self.execute()
        (self.raw / "ecommerce/delta/orders.jsonl").write_bytes(b"bad\n")
        with self.assertRaises(CheckFailed):
            verify_history(self.raw)
        with self.assertRaises(CheckFailed):
            self.execute("second")

    def test_corrupted_manifest(self):
        self.execute()
        path = manifest_path(self.raw, "delta")
        path.write_text("{}")
        with self.assertRaises(CheckFailed):
            verify_history(self.raw)

    def test_invalid_arguments(self):
        for bad in (-1, True, 8761, 2.5):
            with self.assertRaises(ValueError):
                self.execute(hours=bad)
        for bad in (True, 0, 50_001):
            with self.assertRaises(ValueError):
                self.execute(size=bad)
        with self.assertRaises(ValueError):
            self.execute("../other")

    def test_replay_detects_checkpoint_corruption(self):
        self.execute()
        with transaction(self.raw) as db:
            db.execute("UPDATE versions SET digest=? WHERE dataset='orders'", (b"broken",))
        with self.assertRaisesRegex(CheckFailed, "Replayed versions"):
            verify_history(self.raw)

    def test_window_can_move_past_historical_rows(self):
        self.data["payments"][1]["updated_at"] += timedelta(days=3)
        self.execute()
        followup = self.execute("again")["datasets"]["payments"]
        self.assertEqual(followup["source_controls"]["rows"], 1)
        self.assertEqual(followup["unchanged"], 1)
        self.assertEqual(followup["known_rows"], 2)

    def test_too_old_edit_is_out_of_scope_until_wider_run(self):
        self.data["payments"][1]["updated_at"] += timedelta(days=3)
        self.execute()
        self.data["payments"][0]["payment_method"] = "CARD"
        self.assertEqual(self.execute("narrow")["datasets"]["payments"]["compared"], 0)
        self.assertEqual(self.execute("wide", hours=96)["datasets"]["payments"]["updated"], 1)
