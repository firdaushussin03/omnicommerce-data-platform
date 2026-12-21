"""Profile generated attempts against the initial development snapshot."""

import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from _common import development_engine
from extract_payment_references import extract_payment_references
from generate_payments import generate_payments


SEED = 42
ZERO = Decimal("0.00")


def profile(orders, payments):
    """Check initial controls and print the difference between attempts and cash."""
    by_order = defaultdict(list)
    amounts = defaultdict(lambda: ZERO)
    statuses = Counter()
    methods = Counter()
    for row in payments:
        by_order[row["order_id"]].append(row)
        status = row["payment_status"]
        statuses[status] += 1
        methods[row["payment_method"]] += 1
        amounts[status] += row["amount"]

    windows = Counter(
        o["order_status"] for o in orders if o["order_date"] == o["updated_at"]
    )
    retries = [key for key, group in by_order.items() if len(group) == 2]
    gross = amounts["PAID"] + amounts["REFUNDED"]
    net = gross - amounts["REFUNDED"]
    print(f"Source orders: {len(orders):,}")
    print(f"Zero-length windows by order status: {dict(sorted(windows.items()))}")
    print(f"Generated attempts: {len(payments):,}")
    print(f"Distinct orders covered: {len(by_order):,}")
    print(f"Orders with a retry: {len(retries):,}")
    print(f"Payment methods: {dict(sorted(methods.items()))}")
    print("\nLatest attempt states")
    for status in ("PAID", "PENDING", "FAILED", "REFUNDED"):
        print(f"{status:10} {statuses[status]:>8,}   RM {amounts[status]:>16,.2f}")
    print(f"\nTotal attempted: RM {sum(amounts.values(), ZERO):,.2f}")
    print(f"Gross captured:  RM {gross:,.2f}")
    print(f"Full refunds:    RM {amounts['REFUNDED']:,.2f}")
    print(f"Net paid:        RM {net:,.2f}")

    if len({r["payment_id"] for r in payments}) != len(payments):
        raise ValueError("Duplicate payment ID.")
    if set(by_order) != {o["order_id"] for o in orders}:
        raise ValueError("Generated order coverage differs from the source.")

    for order in orders:
        key = order["order_id"]
        group = by_order[key]
        states = [r["payment_status"] for r in group]
        if order["order_status"] == "PENDING":
            allowed = (["PENDING"],)
        elif order["order_status"] == "CANCELLED":
            allowed = (["FAILED"], ["REFUNDED"])
        else:
            allowed = (["PAID"], ["FAILED", "PAID"])
        if states not in allowed:
            raise ValueError(f"{key}: unexpected attempt sequence {states}.")
        if any(r["amount"] != order["order_value"] for r in group):
            raise ValueError(f"{key}: incorrect attempt amount.")

    controls = {
        "orders": (len(orders), 100_000),
        "merchandise": (sum(o["order_value"] for o in orders), Decimal("43510455.90")),
        "paid attempts": (statuses["PAID"], 94_364),
        "pending attempts": (statuses["PENDING"], 547),
        "net paid": (net, Decimal("41031813.04")),
        "attempts": (len(payments), len(orders) + len(retries)),
    }
    for name, (actual, expected) in controls.items():
        if actual != expected:
            raise ValueError(f"{name}: expected {expected:,}, got {actual:,}.")

    for key in dict.fromkeys(["ORD000001", *retries[:1]]):
        print(f"\nExample {key}")
        for row in by_order.get(key, []):
            print(row)


def main():
    with development_engine("ecommerce") as engine:
        orders = extract_payment_references(engine)

    start = perf_counter()
    payments = generate_payments(orders, seed=SEED)
    print(f"Generation time: {perf_counter() - start:.4f} seconds")
    profile(orders, payments)
    print("\nPASS: Generated attempts match the initial payment controls.")
    print("Payments were generated in memory. No database records were modified.")


if __name__ == "__main__":
    main()
