"""Inspect initial payment reconciliation inputs without loading any payments."""

import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from reconciliation.payment_snapshot import extract_payment_snapshot
from source_access import development_engine


def main():
    with development_engine() as engine:
        snapshot = extract_payment_snapshot(engine, seed=42)

    expected = snapshot.expected_payments
    stored = snapshot.actual_payments
    totals = snapshot.actual_order_totals
    zero = Decimal("0.00")
    expected_net = sum(
        (p["amount"] for p in expected if p["payment_status"] == "PAID"), zero
    )
    actual_net = sum((row["net_paid"] for row in totals), zero)
    print("Payment snapshot inspection (read only)")
    print(f"Parent orders: {len(snapshot.references):,}")
    print(f"Expected attempts: {len(expected):,}")
    print(f"Stored attempts: {len(stored):,}")
    print(f"Orders represented in stored payments: {len(totals):,}")
    print(f"Expected net paid: RM {expected_net:,.2f}")
    print(f"Stored net paid: RM {actual_net:,.2f}")
    print(f"Expected minus stored: RM {expected_net - actual_net:,.2f}")

    if (len(snapshot.references), len(expected), expected_net) != (
        100_000, 104_757, Decimal("41031813.04")
    ):
        raise RuntimeError("Unexpected initial seed controls. Check references and seed.")
    if sum(row["attempt_count"] for row in totals) != len(stored):
        raise RuntimeError("SQL attempt counts disagree with the raw payment rows.")
    if not stored:
        print("PRE-LOAD: public.payments is empty. No stored payments to compare.")
    else:
        print("Stored data found. Use full reconciliation to verify individual rows.")
    print("Inspection only. No reconciliation verdict or database changes.")


if __name__ == "__main__":
    main()
