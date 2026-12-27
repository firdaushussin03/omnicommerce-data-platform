"""Build initial, late and corrected fixtures separately from ingestion."""

import csv
from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook

from .files import FIELDS, SUPPLIERS, catalog, require


def write_delivery(folder, supplier, day, version, rows):
    folder.mkdir(parents=True, exist_ok=True)
    ext = SUPPLIERS[supplier][1]
    path = folder / f"{supplier}_{day}_v{version}.{ext}"
    if ext == "csv":
        with path.open("x", encoding="utf-8", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(FIELDS)
            writer.writerows(rows)
    else:
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Inventory")
        sheet.append(FIELDS)
        for row in rows:
            sheet.append(row)
        workbook.save(path)
        workbook.close()


def generate(raw, inbox, base, *, seed=42, start=date(2026, 11, 28), days=3):
    require(type(days) is int and 3 <= days <= 31, "Use 3 to 31 snapshot dates")
    products = catalog(raw, base)
    target = inbox / base
    if target.exists():
        raise FileExistsError("Delivery set exists")
    inbox.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=inbox) as temp:
        staged = Path(temp) / "deliveries"
        for index in range(days):
            day = start + timedelta(days=index)
            group = "late" if index == days - 2 else "initial"
            for supplier, items in products.items():
                rows = []
                for sku, created in items.items():
                    if created > day:
                        continue
                    token = f"{seed}/{supplier}/{sku}/{day}".encode()
                    quantity = int.from_bytes(sha256(token).digest()[:4], "big") % 251
                    rows.append([supplier, sku, SUPPLIERS[supplier][0], quantity, day])
                require(rows, "No eligible inventory on requested day")
                write_delivery(staged / group, supplier, day, 1, rows)
                if index == days - 1 and supplier == "SUP001":
                    rows[0][3] += 7
                    write_delivery(staged / "correction", supplier, day, 2, rows)
        schedule = {
            group: sorted(p.name for p in (staged / group).iterdir())
            for group in ("initial", "late", "correction")
        }
        (staged / "deliveries.json").write_text(
            json.dumps(schedule, indent=2) + "\n", encoding="utf-8",
        )
        os.rename(staged, target)
    return target
