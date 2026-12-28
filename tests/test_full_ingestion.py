"""Exercise the real filesystem, codec and Phase 3 reconciliation with fake connections."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from ingestion.quality import SUITE_SIZES
from ingestion.extract import inspect_file, reconcile_page
from ingestion.records import CheckFailed, FIELDS, decode, encode, money, prepare
from ingestion.snapshot import manifest_path, run_full, verify_run


def sample():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    price = Decimal("6.14")
    rows = {
        "customers": [("CUST00001", "Nur Éva\nA", "test@example.com", start.replace(tzinfo=None))],
        "customer_addresses": [("A1", "CUST00001", "Kuala Lumpur", "KL", "01234")],
        "products": [("PROD00001", "SKU1", "Pen", price, True, start, start)],
        "orders": [("ORD000007", "CUST00001", start, "DELIVERED", start)],
        "order_items": [("OIT000001", "ORD000007", "PROD00001", 1, price)],
        "payments": [
            ("PAY00000701", "ORD000007", price, "EWALLET", "FAILED", start, start),
            ("PAY00000702", "ORD000007", price, "FPX", "PAID", start, start),
        ],
    }
    return {t: [dict(zip(FIELDS[t], r, strict=True)) for r in records]
            for t, records in rows.items()}


class Result:
    def __init__(self, data, names):
        self.data, self.names = data, names

    def keys(self):
        return self.names

    def one(self):
        return self.data

    def mappings(self):
        return self.data


class FakeConnection:
    def __init__(self, data):
        self.data = data

    def exec_driver_sql(self, sql, params=None):
        table = sql.split(" FROM ")[1].split()[0].split(".")[-1]
        rows = self.data[table]
        if sql.startswith("SELECT COUNT"):
            totals = {"order_items": (1, Decimal("6.14")),
                      "payments": (Decimal("12.28"), Decimal("6.14"))}
            return Result((len(rows), len(rows), *totals.get(table, ())), ())
        key = FIELDS[table][0]
        if " WHERE " in sql:
            rows = [row for row in rows if row[key] > params[0]]
        return Result(rows[:params[-1]], list(rows[0]) if rows else FIELDS[table])


def quality(path, table, reports):
    return [{"rows": len(path.read_bytes().splitlines()), "passed": SUITE_SIZES[table], "docs": "mock"}]


class TestFullIngestion(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.raw = Path(temp.name) / "raw"
        self.data = sample()
        self.calls = []
        self.path = manifest_path(self.raw, "test")

    @contextmanager
    def session(self, source, purpose):
        self.calls.append((source, purpose))
        yield FakeConnection(self.data)

    def land(self, name="test", size=1, gx=quality):
        return run_full(name, size, raw=self.raw, reports=self.raw.parent / "gx",
                        session=self.session, quality=gx)

    def test_full_round_trip(self):
        summary = self.land()
        self.assertEqual(self.calls, [("crm", "ingest"), ("ecommerce", "ingest")])
        self.assertEqual(summary, verify_run("test", self.raw))
        self.assertEqual(summary["total_rows"], 7)
        self.assertEqual(len(summary["datasets"]), 6)
        info = summary["datasets"]["payments"]
        self.assertEqual(info["pages"], 2)
        self.assertEqual(info["raw_controls"]["attempted_rm"], "12.28")
        self.assertEqual(info["raw_controls"]["net_paid_rm"], "6.14")
        self.assertNotIn("example.com", self.path.read_text())

    def test_verify_pre_refactor_full_manifest(self):
        report = self.land()
        report["version"] = 1
        for name in ("customers", "customer_addresses", "products", "orders"):
            report["datasets"][name].pop("gx")
        self.path.write_text(json.dumps(report))
        self.assertEqual(verify_run("test", self.raw), report)

    def test_full_quality_required_on_every_new_dataset(self):
        report = self.land()
        self.assertEqual(report["version"], 2)
        for table, info in report["datasets"].items():
            with self.subTest(table=table):
                evidence = info.pop("gx")
                self.path.write_text(json.dumps(report))
                with self.assertRaises(CheckFailed):
                    verify_run("test", self.raw)
                info["gx"] = evidence

    def test_last_partial_page(self):
        self.assertEqual(self.land(size=3)["datasets"]["payments"]["pages"], 1)

    def test_controls_follow_changed_population(self):
        self.land()
        self.data["customers"].append(dict(self.data["customers"][0], customer_id="CUST00002"))
        self.assertEqual(self.land("second")["total_rows"], 8)
        self.assertEqual(verify_run("test", self.raw)["total_rows"], 7)

    def test_no_overwrite(self):
        self.land()
        original = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            self.land()
        self.assertEqual(self.path.read_bytes(), original)

    def test_run_id_guard(self):
        for name in ("", "../other", ".", "/tmp", "raw/a", "x" * 65):
            with self.assertRaises(ValueError):
                self.land(name)
        self.assertFalse(self.raw.exists())

    def test_batch_guard(self):
        for size in (0, -1, True, 50_001, 1.2):
            with self.assertRaises(ValueError):
                self.land(size=size)

    def test_empty_table_is_failure(self):
        self.data["payments"] = []
        with self.assertRaises(CheckFailed):
            self.land()
        self.assertEqual(json.loads(self.path.read_text())["status"], "FAIL")
        self.assertFalse((self.raw / "crm" / "test").exists())

    def test_extraction_error_never_publishes(self):
        del self.data["orders"]
        with self.assertRaises(KeyError):
            self.land()
        report = json.loads(self.path.read_text())
        self.assertEqual(report["status"], "ERROR")
        self.assertEqual(report["stage"], "extract orders")
        with self.assertRaises(CheckFailed):
            verify_run("test", self.raw)

    def test_gx_failure_blocks_publication(self):
        def reject(*args):
            raise CheckFailed("quality")
        with self.assertRaises(CheckFailed):
            self.land(gx=reject)
        self.assertFalse((self.raw / "ecommerce" / "test").exists())
        self.assertEqual(json.loads(self.path.read_text())["status"], "FAIL")

    def test_missing_quality_evidence(self):
        with self.assertRaises(CheckFailed):
            self.land(gx=lambda *args: [])

    def test_unexpected_column(self):
        self.data["customers"][0]["extra"] = 1
        with self.assertRaises(CheckFailed):
            self.land()

    def test_control_mismatch(self):
        self.data["order_items"][0]["quantity"] = 2
        with self.assertRaises(CheckFailed):
            self.land()

    def test_duplicate_boundary(self):
        self.data["payments"][1]["payment_id"] = "PAY00000701"
        with self.assertRaises(CheckFailed):
            self.land()

    def test_file_modified_equal_totals(self):
        summary = self.land()
        info = summary["datasets"]["payments"]
        file = self.raw / info["file"]
        file.write_bytes(file.read_bytes().replace(b"FPX", b"XXX"))
        self.assertEqual(inspect_file(file, "payments")[0], info["source_controls"])
        with self.assertRaises(CheckFailed):
            verify_run("test", self.raw)

    def test_missing_file(self):
        summary = self.land()
        (self.raw / summary["datasets"]["customers"]["file"]).unlink()
        with self.assertRaises(FileNotFoundError):
            verify_run("test", self.raw)

    def test_manifest_path_substitution(self):
        manifest = self.land()
        manifest["datasets"]["orders"]["file"] = "../other"
        self.path.write_text(json.dumps(manifest))
        with self.assertRaises(CheckFailed):
            verify_run("test", self.raw)

    def test_reconciliation_catches_change(self):
        row = self.data["payments"][0]
        with self.assertRaises(CheckFailed):
            reconcile_page("payments", [row], [dict(row, amount=Decimal("6.15"))])

    def test_money_preserves_sen(self):
        self.assertEqual(money(Decimal("697.8")), "697.80")
        for bad in (6.14, Decimal("1.001"), Decimal("NaN")):
            with self.assertRaises(CheckFailed):
                money(bad)

    def test_codec_round_trip(self):
        for table, records in self.data.items():
            for record in records:
                row = prepare(table, record)
                line = encode(table, row)
                self.assertEqual(line.count(b"\n"), 1)
                self.assertEqual(decode(table, line), row)
        self.assertIn(b'"01234"', encode("customer_addresses", self.data["customer_addresses"][0]))

    def test_timestamp_conversion(self):
        row = self.data["orders"][0]
        row["updated_at"] = datetime(2026, 1, 1, 8, tzinfo=timezone(timedelta(hours=8)))
        self.assertEqual(decode("orders", encode("orders", row))["updated_at"], row["order_date"])
        row["updated_at"] = datetime(2026, 1, 1)
        with self.assertRaises(ValueError):
            encode("orders", row)

    def test_truncated_line(self):
        with self.assertRaises(CheckFailed):
            decode("products", b'{"product_id":"P1"')
