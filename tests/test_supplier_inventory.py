"""Real CSV, XLSX, JSONL and Pandas. GX is exercised in the integration suite."""

from datetime import UTC, datetime
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook

from ingestion.inventory.files import catalog, digest, identify, parse, reconcile
from ingestion.inventory.generate import generate
from ingestion.inventory.landing import exclusive, ingest, verify
from ingestion.records import CheckFailed, encode
from ingestion.snapshot import manifest_path, save


def product_fixture(raw, base="base", total=8, active=6):
    stamp = datetime(2025, 1, 1, tzinfo=UTC)
    content = b"".join(
        encode("products", dict(
            product_id=f"PROD{i:05}", sku=f"SKU-{i}", product_name=f"Item {i}",
            unit_price=Decimal("7.10"), is_active=i <= active, created_at=stamp,
            updated_at=stamp,
        )) for i in range(1, total + 1)
    )
    path = raw / "ecommerce" / base / "products.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    counts = {"rows": total, "unique_keys": total}
    info = dict(source="ecommerce", dataset="products", file=path.relative_to(raw).as_posix(),
                compared=total, source_controls=counts, raw_controls=counts,
                bytes=len(content), sha256=digest(content), status="PASS")
    manifest = manifest_path(raw, base)
    manifest.parent.mkdir(parents=True)
    save(manifest, dict(mode="full", status="PASS", run_id=base, datasets={"products": info}))


def fake_quality(rows, output):
    return dict(rows=len(rows), passed=9, docs="test")


class TestSupplierInventory(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.raw = root / "raw"
        self.inbox = root / "inbox"
        product_fixture(self.raw)
        self.folder = generate(self.raw, self.inbox, "base")
        self.csv = sorted((self.folder / "initial").glob("*.csv"))[0]
        self.xlsx = sorted((self.folder / "initial").glob("*.xlsx"))[0]
        self.products = catalog(self.raw, "base")

    def run_batch(self, batch="initial", run="first", validate=fake_quality):
        return ingest("base", self.folder / batch, run, raw=self.raw, validate=validate)

    def test_initial_files_and_original_bytes(self):
        report = self.run_batch()
        self.assertEqual(report["written"], 12)
        self.assertEqual(report["gx"]["rows"], 12)
        for path in (self.csv, self.xlsx):
            stored = self.raw / "inventory/base/first" / path.name
            self.assertEqual(stored.read_bytes(), path.read_bytes())
        self.assertEqual(verify("base", self.raw)["accepted_files"], 4)

    def test_reordered_redelivery_is_skipped(self):
        self.run_batch()
        header, *body = self.csv.read_text().splitlines()
        self.csv.write_text("\n".join([header, *reversed(body)]) + "\n")
        report = self.run_batch(run="repeat")
        self.assertEqual(report["written"], 0)
        self.assertIsNone(report["gx"])
        self.assertEqual(verify("base", self.raw)["runs"], 2)

    def test_late_and_correction(self):
        self.run_batch()
        before = verify("base", self.raw)
        late = self.run_batch("late", "second")
        self.assertEqual([x["kind"] for x in late["deliveries"]], ["late", "late"])
        self.assertEqual(late["written"], 6)
        self.assertEqual(verify("base", self.raw)["latest_day_units"], before["latest_day_units"])
        correction = self.run_batch("correction", "third")
        self.assertEqual(correction["written"], 3)
        self.assertEqual(correction["deliveries"][0]["kind"], "correction")
        after = verify("base", self.raw)
        self.assertEqual(after["current_rows"], 18)
        self.assertEqual(after["accepted_files"], 7)
        self.assertEqual(after["latest_day_units"], before["latest_day_units"] + 7)
        self.assertEqual(self.run_batch(run="old")["written"], 0)
        self.assertEqual(verify("base", self.raw)["latest_day_units"], after["latest_day_units"])

    def test_same_version_conflict(self):
        self.run_batch()
        lines = self.csv.read_text().splitlines()
        lines[1] = self.replace(lines[1], 3, "9999")
        self.csv.write_text("\n".join(lines))
        with self.assertRaisesRegex(CheckFailed, "different data"):
            self.run_batch(run="conflict")
        self.assertEqual(verify("base", self.raw)["runs"], 1)

    def test_version_gap(self):
        with self.assertRaisesRegex(CheckFailed, "earlier"):
            self.run_batch("correction")
        self.assertEqual(self.run_batch(run="retry")["written"], 12)

    def test_bad_filename(self):
        for name in ["../a.csv", "SUP001_2026-02-30_v1.csv", "SUP001_2026-11-30_v1.xlsx",
                     "SUP002_2026-11-30_v0.xlsx"]:
            with self.assertRaises(CheckFailed):
                identify(name)

    @staticmethod
    def replace(line, index, value):
        fields = line.split(",")
        fields[index] = value
        return ",".join(fields)

    def test_csv_domain(self):
        header, first, *body = self.csv.read_text().splitlines()
        for i, val in [(0, "SUP002"), (1, "PROD00007"), (1, "PROD00002"), (2, "WH002"),
                       (3, "-1"), (3, "1.3"), (3, ""), (3, "2147483648"), (4, "2026-01-01")]:
            content = "\n".join([header, self.replace(first, i, val), *body]).encode()
            with self.assertRaises(CheckFailed):
                parse(self.csv.name, content, self.products)

    def test_csv_schema_duplicates_and_coverage(self):
        header, first, *body = self.csv.read_text().splitlines()
        for rows in [[header, *body], [header, first, first, *body], [header + ",extra", first],
                     [header, first + ",extra", *body], []]:
            with self.assertRaises(CheckFailed):
                parse(self.csv.name, "\n".join(rows).encode(), self.products)

    def test_excel_rejects_formulas_boolean_null_and_fractional(self):
        for value in ["=1+2", True, None, 1.5]:
            book = load_workbook(self.xlsx)
            book.active["D2"] = value
            book.save(self.xlsx)
            book.close()
            with self.assertRaises(CheckFailed):
                parse(self.xlsx.name, self.xlsx.read_bytes(), self.products)

    def test_missing_whole_delivery(self):
        self.xlsx.unlink()
        with self.assertRaisesRegex(CheckFailed, "delivery file"):
            self.run_batch()

    def test_first_files_do_not_commit_if_later_file_fails(self):
        self.xlsx.write_bytes(b"broken workbook")
        with self.assertRaises(CheckFailed):
            self.run_batch()
        self.assertEqual(json.loads(manifest_path(self.raw, "first").read_text())["status"], "FAIL")
        with self.assertRaisesRegex(CheckFailed, "No committed"):
            verify("base", self.raw)

    def test_failed_quality_retry(self):
        with self.assertRaises(CheckFailed):
            self.run_batch(validate=lambda rows, output: dict(rows=len(rows), passed=8))
        self.assertEqual(self.run_batch(run="retry")["written"], 12)
        self.assertEqual(verify("base", self.raw)["runs"], 1)

    def test_same_run_id_refused(self):
        self.run_batch()
        with self.assertRaises(FileExistsError):
            self.run_batch()

    def test_generation_refuses_overwrite(self):
        with self.assertRaises(FileExistsError):
            generate(self.raw, self.inbox, "base")

    def test_reproducible_and_configurable(self):
        other = generate(self.raw, self.inbox / "more", "base", days=4)
        self.assertEqual(len(list((other / "initial").iterdir())), 6)
        for path in (self.csv, self.xlsx):
            same = other / "initial" / path.name
            self.assertEqual(parse(path.name, path.read_bytes(), self.products),
                             parse(path.name, same.read_bytes(), self.products))

    def test_corrupt_product_artifact(self):
        (self.raw / "ecommerce/base/products.jsonl").write_bytes(b"")
        with self.assertRaises(CheckFailed):
            self.run_batch()

    def test_original_drift(self):
        self.run_batch()
        (self.raw / "inventory/base/first" / self.xlsx.name).write_bytes(b"bad")
        with self.assertRaisesRegex(CheckFailed, "Original"):
            verify("base", self.raw)

    def test_equal_units_can_hide_offsetting_errors(self):
        self.run_batch()
        normalized = self.raw / "inventory/base/first" / (self.csv.name + ".jsonl")
        expected = parse(self.csv.name, self.csv.read_bytes(), self.products)
        rows = [dict(r) for r in expected]
        rows[0]["stock_quantity"] += 1
        rows[1]["stock_quantity"] -= 1
        normalized.write_text("".join(json.dumps(row) + "\n" for row in rows))
        with self.assertRaisesRegex(CheckFailed, "mismatch"):
            reconcile(expected, normalized)
        with self.assertRaisesRegex(CheckFailed, "Normalized"):
            verify("base", self.raw)

    def test_missing_manifest(self):
        self.run_batch()
        manifest_path(self.raw, "first").unlink()
        with self.assertRaisesRegex(CheckFailed, "Missing inventory manifest"):
            verify("base", self.raw)

    def test_concurrent_writer_rejected(self):
        with exclusive(self.raw), self.assertRaises(BlockingIOError):
            self.run_batch()
