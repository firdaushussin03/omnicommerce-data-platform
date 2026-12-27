"""Exercise the project GX runner with real CSV and Excel data in isolation."""

from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from ingestion.inventory.files import SUPPLIERS, parse
from ingestion.inventory.generate import write_delivery
from ingestion.inventory.landing import quality
from ingestion.records import CheckFailed


class TestInventoryQuality(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rows = []
        day = date(2026, 11, 30)
        for number, (supplier, (warehouse, _)) in enumerate(SUPPLIERS.items()):
            product = f"PROD{number+1:05d}"
            folder = self.root / supplier
            write_delivery(folder, supplier, day, 1, [[supplier, product, warehouse, number, day]])
            path, = folder.iterdir()
            lookup = {supplier: {product: date(2025, 1, 1)}}
            self.rows.extend(parse(path.name, path.read_bytes(), lookup))

    def test_inventory_data_docs(self):
        result = quality(self.rows, self.root)
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["passed"], 9)
        self.assertTrue((self.root / result["docs"]).is_file())

    def test_inventory_negative_stock_fails_gx(self):
        self.rows[0]["stock_quantity"] = -1
        with self.assertRaisesRegex(CheckFailed, "GX failure"):
            quality(self.rows, self.root)
