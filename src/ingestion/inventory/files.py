"""Two simulated supplier contracts. Each delivery replaces one supplier-day."""

import csv
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO, StringIO
import json
import re
from zipfile import BadZipFile

from openpyxl import load_workbook

from ingestion.extract import check_file
from ingestion.records import CheckFailed, decode
from ingestion.snapshot import manifest_path
from reconciliation.comparisons import compare_records
from reconciliation.normalization import normalize_records


SUPPLIERS = {"SUP001": ("WH001", "csv"), "SUP002": ("WH002", "xlsx")}
FIELDS = ("supplier_id", "product_id", "warehouse_id", "stock_quantity", "snapshot_date")
KEY = [c for c in FIELDS if c != "stock_quantity"]
TYPES = {c: ("integer" if c == "stock_quantity" else "string") for c in FIELDS}
MAX_SIZE = 8 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise CheckFailed(message)


def catalog(raw, base):
    """Check the specific product artifact needed by this source."""
    report = json.loads(manifest_path(raw, base).read_text(encoding="utf-8"))
    info = report["datasets"]["products"]
    relative = f"ecommerce/{base}/products.jsonl"
    require(report["mode"] == "full" and report["status"] == "PASS"
            and report["run_id"] == base and info["status"] == "PASS"
            and info["file"] == relative and info["source"] == "ecommerce"
            and info["dataset"] == "products", "Expected a completed full product snapshot")
    path = raw / relative
    require(check_file(path, "products", info) == info["raw_controls"], "Catalog drift")
    with path.open("rb") as stream:
        products = [decode("products", line) for line in stream]
    active = [row for row in products if row["is_active"]]
    require(len(active) >= 2, "Expected at least two active products")
    return {
        supplier: {p["product_id"]: p["created_at"].date() for p in active[i::2]}
        for i, supplier in enumerate(SUPPLIERS)
    }


def identify(name):
    match = re.fullmatch(r"(SUP00[12])_([0-9]{4}-[0-9]{2}-[0-9]{2})_v([1-9][0-9]{0,5})\.(csv|xlsx)", name)
    require(match, "Expected SUP001_YYYY-MM-DD_v1.csv or SUP002_YYYY-MM-DD_v1.xlsx")
    supplier, day, version, extension = match.groups()
    require(extension == SUPPLIERS[supplier][1], "Wrong supplier file format")
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise CheckFailed("Invalid delivery date") from exc
    return supplier, day, int(version)


def cells(payload, excel):
    if not excel:
        yield from csv.reader(StringIO(payload.decode("utf-8-sig"), newline=""), strict=True)
        return
    book = load_workbook(BytesIO(payload), read_only=True, data_only=False, keep_links=False)
    try:
        require(book.sheetnames == ["Inventory"], "Expected only the Inventory sheet")
        sheet = book["Inventory"]
        sheet.reset_dimensions()
        for row in sheet.iter_rows():
            require(all(c.data_type not in {"f", "e"} for c in row), "Formula or Excel error")
            yield [c.value for c in row]
    finally:
        book.close()


def parse(name, payload, products):
    supplier, day, _ = identify(name)
    expected = {sku for sku, created in products[supplier].items()
                if created <= date.fromisoformat(day)}
    excel = name.endswith(".xlsx")
    require(0 < len(payload) <= MAX_SIZE, "Empty or oversized source")
    stream = cells(payload, excel)
    rows, seen = [], set()
    try:
        require(tuple(next(stream, ())) == FIELDS, "Wrong header or column order")
        for number, values in enumerate(stream, 2):
            require(len(values) == 5, f"Wrong field count on row {number}")
            sid, sku, warehouse, quantity, stamp = values
            if isinstance(stamp, datetime):
                require(stamp.time() == datetime.min.time(), "Snapshot must be a date")
                stamp = stamp.date()
            if isinstance(stamp, date):
                stamp = stamp.isoformat()
            require((sid, warehouse, stamp) == (supplier, SUPPLIERS[supplier][0], day),
                    f"Supplier, warehouse or day mismatch on row {number}")
            require(sku in expected, f"Ineligible product on row {number}")
            require(sku not in seen, f"Duplicate product key on row {number}")
            if not excel:
                require(re.fullmatch(r"[0-9]{1,10}", quantity), f"Invalid stock on row {number}")
                quantity = int(quantity)
            require(type(quantity) is int and 0 <= quantity <= 2_147_483_647,
                    f"Stock must be a nonnegative integer on row {number}")
            rows.append(dict(zip(FIELDS, (sid, sku, warehouse, quantity, day), strict=True)))
            seen.add(sku)
    except (UnicodeError, csv.Error, BadZipFile, ValueError, KeyError) as exc:
        if isinstance(exc, CheckFailed):
            raise
        raise CheckFailed("Malformed supplier file") from exc
    finally:
        stream.close()
    require(rows and seen == expected, "Incomplete supplier snapshot")
    return sorted(rows, key=lambda row: row["product_id"])


def canonical(rows):
    return b"".join((json.dumps(row, separators=(",", ":")) + "\n").encode() for row in rows)


def digest(payload):
    return sha256(payload).hexdigest()


def controls(rows):
    return {"rows": len(rows), "units": sum(row["stock_quantity"] for row in rows)}


def reconcile(expected, path):
    with path.open(encoding="utf-8") as stream:
        actual = [json.loads(line) for line in stream]
    result = compare_records(
        normalize_records(expected, column_types=TYPES),
        normalize_records(actual, column_types=TYPES),
        key_columns=KEY, compare_columns=["stock_quantity"],
    )
    require(result["matches"] and controls(expected) == controls(actual),
            "Inventory source-to-raw mismatch")
    return actual
