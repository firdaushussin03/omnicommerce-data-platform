"""Business rules for a complete initial payment snapshot, in any row order."""

from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from re import fullmatch

from extract_payment_references import normalize_payment_references


PAYMENT_COLUMNS = (
    "payment_id", "order_id", "amount", "payment_method",
    "payment_status", "created_at", "updated_at",
)
METHODS = ("CARD", "FPX", "EWALLET")
STATES = ("PAID", "PENDING", "FAILED", "REFUNDED")
PAYMENT_ID_PATTERN = r"^PAY[0-9]{6}0[12]$"
ORDER_ID_PATTERN = r"^ORD[0-9]{6}$"


def _utc(row, field):
    value = row[field]
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError(f"{row['payment_id']}: {field} must be timezone-aware.")
    return value.astimezone(timezone.utc)


def _check_attempt(row, order):
    key = row["payment_id"]
    if key[3:9] != order["order_id"][3:]:
        raise ValueError(f"{key}: payment ID does not match order_id.")
    if row["payment_method"] not in METHODS:
        raise ValueError(f"{key}: invalid payment_method.")
    if row["payment_status"] not in STATES:
        raise ValueError(f"{key}: invalid payment_status.")

    # The reference normalizer already enforces positive NUMERIC(12,2) values.
    amount = row["amount"]
    if not isinstance(amount, Decimal) or not amount.is_finite():
        raise ValueError(f"{key}: amount must be a finite Decimal.")
    if amount != order["order_value"]:
        raise ValueError(f"{key}: amount differs from the order basket.")

    created = _utc(row, "created_at")
    updated = _utc(row, "updated_at")
    if not order["order_date"] <= created <= updated <= order["updated_at"]:
        raise ValueError(f"{key}: invalid chronology for this order.")


def _check_sequence(order, attempts):
    key = order["order_id"]
    attempts.sort(key=lambda row: row["payment_id"])
    states = tuple(row["payment_status"] for row in attempts)
    if not attempts or attempts[0]["payment_id"][-2:] != "01":
        raise ValueError(f"{key}: missing first attempt.")

    start, end = order["order_date"], order["updated_at"]
    first = attempts[0]
    if _utc(first, "created_at") != start:
        raise ValueError(f"{key}: first attempt must start at checkout.")

    status = order["order_status"]
    if status == "PENDING":
        if states != ("PENDING",) or _utc(first, "updated_at") != start:
            raise ValueError(f"{key}: pending order requires one unchanged PENDING attempt.")
    elif status == "CANCELLED":
        if states not in (("FAILED",), ("REFUNDED",)):
            raise ValueError(f"{key}: invalid cancelled order payment sequence.")
        if states == ("REFUNDED",) and (end <= start or _utc(first, "updated_at") != end):
            raise ValueError(f"{key}: refund must occur at cancellation after checkout.")
    elif status in ("CONFIRMED", "SHIPPED", "DELIVERED"):
        if states not in (("PAID",), ("FAILED", "PAID")):
            raise ValueError(f"{key}: expected PAID or FAILED followed by PAID.")
        if len(attempts) == 2:
            failed = _utc(first, "updated_at")
            retry = _utc(attempts[1], "created_at")
            paid = _utc(attempts[1], "updated_at")
            # Initial simulator reserves one second for each of these three steps.
            if min(failed - start, retry - failed, paid - retry) < timedelta(seconds=1):
                raise ValueError(f"{key}: invalid retry chronology.")
    else:
        raise ValueError(f"{key}: unsupported order_status.")


def validate_payments(payments, references) -> None:
    """Raise ValueError on the first invalid row or order. Never regenerate data."""
    orders = {
        order["order_id"]: order
        for order in normalize_payment_references(references)
    }
    seen = set()
    grouped = defaultdict(list)
    for position, row in enumerate(payments, start=1):
        if not isinstance(row, Mapping) or set(row) != set(PAYMENT_COLUMNS):
            raise ValueError(f"Row {position}: unexpected payment schema.")
        payment_id = row["payment_id"]
        if not isinstance(payment_id, str) or not fullmatch(PAYMENT_ID_PATTERN, payment_id):
            raise ValueError(f"Row {position}: invalid payment_id.")
        if payment_id in seen:
            raise ValueError(f"Duplicate payment_id: {payment_id}")
        seen.add(payment_id)
        key = row["order_id"]
        if not isinstance(key, str) or key not in orders:
            raise ValueError(f"{payment_id}: unknown order_id.")
        _check_attempt(row, orders[key])
        grouped[key].append(row)

    for key, order in orders.items():
        _check_sequence(order, grouped[key])
