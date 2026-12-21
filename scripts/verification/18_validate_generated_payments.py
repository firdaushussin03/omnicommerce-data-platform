"""Read development orders, generate payments in memory and verify the initial seed."""

import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from _common import development_engine
from extract_payment_references import extract_payment_references
from generate_payments import generate_payments
from validate_payments import validate_payments
from validation.expectations.payments import check_payment_frame


# Specific to the seed-42 development dataset. Keep these out of reusable rules.
BASELINE = {
    "PAID": (94_364, Decimal("41031813.04")),
    "FAILED": (7_793, Decimal("3378816.99")),
    "REFUNDED": (2_053, Decimal("900931.25")),
    "PENDING": (547, Decimal("240219.20")),
}


def check_initial_totals(rows):
    counts = Counter()
    totals = Counter()
    for row in rows:
        status = row["payment_status"]
        counts[status] += 1
        totals[status] += row["amount"]
    for status, expected in BASELINE.items():
        actual = (counts[status], totals[status])
        print(f"{status:10} {actual[0]:>7,}   RM {actual[1]:>14,.2f}")
        if actual != expected:
            raise ValueError(f"{status}: expected {expected}, got {actual}.")
    if set(counts) != set(BASELINE):
        raise ValueError("Unexpected attempt status.")
    print(f"Total attempted: RM {sum(totals.values()):,.2f}")
    print(f"Net paid: RM {totals['PAID']:,.2f}")


def main():
    with development_engine("ecommerce") as engine:
        orders = extract_payment_references(engine)
    rows = generate_payments(orders, seed=42)
    print(f"Orders: {len(orders):,} | Attempts: {len(rows):,}")
    validate_payments(rows, orders)
    print("PASS: Payment amounts, references, chronology and order lifecycles.")
    if len(orders) != 100_000 or len(rows) != 104_757:
        raise ValueError("Unexpected initial population.")
    check_initial_totals(rows)
    print("PASS: Initial seed controls.")

    result = check_payment_frame(pd.DataFrame.from_records(rows))
    print("GX statistics:", result.statistics)
    for check in result.results:
        if not check.success:
            print("FAIL:", check.expectation_config)
    if not result.success or result.statistics["successful_expectations"] != 15:
        raise ValueError("Payment quality checks failed or incomplete.")
    print("PASS: All 15 GX expectations passed.")
    print("No payment records were written.")


if __name__ == "__main__":
    main()
