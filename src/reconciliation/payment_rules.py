"""Payment-specific controls for the seed-42 initial snapshot."""

from decimal import Decimal, Inexact, localcontext

from reconciliation.comparisons import group_totals


ZERO = Decimal("0.00")
ORDER_PAYMENT_TYPES = {
    "order_id": "string",
    "attempt_count": "integer",
    "paid_count": "integer",
    "attempted_value": "decimal",
    "gross_captured": "decimal",
    "refunded_value": "decimal",
    "net_paid": "decimal",
}

# Observed initial controls. Never learn this baseline from the current DB.
INITIAL_PAYMENT_CONTROLS = {
    "parent_orders": 100_000,
    "covered_orders": 100_000,
    "attempts": 104_757,
    "statuses": {
        "PAID": {"count": 94_364, "amount": Decimal("41031813.04")},
        "FAILED": {"count": 7_793, "amount": Decimal("3378816.99")},
        "REFUNDED": {"count": 2_053, "amount": Decimal("900931.25")},
        "PENDING": {"count": 547, "amount": Decimal("240219.20")},
    },
}


def payment_order_totals(frame):
    """Compute expected per-order totals independently of the PostgreSQL query."""
    paid = frame["payment_status"].eq("PAID")
    refunded = frame["payment_status"].eq("REFUNDED")
    data = frame.assign(
        paid_count=paid.astype(int),
        attempted_value=frame["amount"],
        gross_captured=frame["amount"].where(paid | refunded, ZERO),
        refunded_value=frame["amount"].where(refunded, ZERO),
        net_paid=frame["amount"].where(paid, ZERO),
    )
    return group_totals(
        data,
        key_columns=["order_id"],
        sum_columns=["paid_count", "attempted_value", "gross_captured",
                     "refunded_value", "net_paid"],
    ).rename(columns={"row_count": "attempt_count"})


def payment_controls(frame, parent_count):
    """Count attempts and their face values in every observed state."""
    grouped = group_totals(
        frame, key_columns=["payment_status"], sum_columns=["amount"]
    )
    return {
        "parent_orders": parent_count,
        "covered_orders": int(frame["order_id"].nunique()),
        "attempts": len(frame),
        "statuses": {
            row.payment_status: {"count": int(row.row_count), "amount": row.amount}
            for row in grouped.itertuples(index=False)
        },
    }


def financial_totals(statuses):
    """A fully refunded capture contributes zero to net paid."""
    paid = statuses.get("PAID", {}).get("amount", ZERO)
    refunds = statuses.get("REFUNDED", {}).get("amount", ZERO)
    with localcontext() as context:
        context.prec = 40
        context.traps[Inexact] = True
        return {
            "attempted_value": sum((s["amount"] for s in statuses.values()), ZERO),
            "gross_captured": paid + refunds,
            "refunded_value": refunds,
            "net_paid": paid,
        }
