"""Verify the initial order snapshot using the existing development guard."""

import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from _common import development_engine
from extract_payment_references import extract_payment_references


# These are initial seed controls from 08_inspect_payment_sources.sql.
# Keep them outside the extractor so it can process smaller test datasets.
BASELINE = {
    "DELIVERED": (90429, Decimal("39328750.37")),
    "SHIPPED": (3027, Decimal("1291474.00")),
    "CONFIRMED": (908, Decimal("411588.67")),
    "CANCELLED": (5089, Decimal("2238423.66")),
    "PENDING": (547, Decimal("240219.20")),
}


def verify(rows):
    counts = Counter()
    values = Counter()
    lines = units = same_time = 0
    for row in rows:
        status = row["order_status"]
        counts[status] += 1
        values[status] += row["order_value"]
        lines += row["item_count"]
        units += row["total_units"]
        if row["order_date"] == row["updated_at"]:
            same_time += 1

    controls = {
        "Orders": (len(rows), 100_000),
        "Unique orders": (len({r["order_id"] for r in rows}), 100_000),
        "Item lines": (lines, 245_070),
        "Units": (units, 347_701),
        "Merchandise (RM)": (sum(values.values()), Decimal("43510455.90")),
    }
    for status, (expected_count, expected_amount) in BASELINE.items():
        controls[f"{status} orders"] = (counts[status], expected_count)
        controls[f"{status} (RM)"] = (values[status], expected_amount)

    errors = []
    for name, (actual, expected) in controls.items():
        if actual != expected:
            errors.append(f"{name}: expected {expected:,}, got {actual:,}")
        print(f"{name}: {actual:,}")
    print(f"Exact zero-length order windows: {same_time:,}")
    if errors:
        raise ValueError("Initial snapshot mismatch\n" + "\n".join(errors))
    print("First reference:", rows[0])
    print("PASS: Payment references match the initial order controls.")


def main():
    with development_engine("ecommerce") as engine:
        rows = extract_payment_references(engine)
    verify(rows)


if __name__ == "__main__":
    main()
