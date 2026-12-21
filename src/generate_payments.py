"""Generate the latest state of each payment attempt for the initial seed.

Each attempt covers the whole basket. Methods have equal probability.
For eligible paid orders, 5% is the chance of a failed attempt before
success. For cancelled orders with a positive window, 40% is the chance
of a full refund at cancellation. These are simulated probabilities.

A REFUNDED row represents an earlier capture followed by a full return.
Count only PAID rows for net payments in this latest-state snapshot.
"""

from datetime import timedelta
from random import Random

from extract_payment_references import normalize_payment_references


PAYMENT_METHODS = ("CARD", "FPX", "EWALLET")
PAID_ORDER_STATUSES = {"CONFIRMED", "SHIPPED", "DELIVERED"}

# Simulation choices, independent of the observed order status distribution.
RETRY_PERCENT = 5
REFUND_PERCENT = 40
SECOND = timedelta(seconds=1)


def _attempt(order, rng, number, status, created, updated):
    """The last two digits identify the attempt within this order."""
    return {
        "payment_id": f"PAY{order['order_id'][3:]}{number:02d}",
        "order_id": order["order_id"],
        "amount": order["order_value"],
        "payment_method": rng.choice(PAYMENT_METHODS),
        "payment_status": status,
        "created_at": created,
        "updated_at": updated,
    }


def _for_order(order, seed):
    # A per-order stream keeps existing orders stable when others are added.
    rng = Random(f"{seed}:{order['order_id']}")
    start = order["order_date"]
    end = order["updated_at"]
    status = order["order_status"]

    if status == "PENDING":
        return [_attempt(order, rng, 1, "PENDING", start, start)]

    # Payment processing is near checkout even for deliveries days later.
    # The interval below is in whole seconds and never exceeds the order window.
    seconds = (end - start) // SECOND
    if status == "CANCELLED":
        if end > start and rng.randrange(100) < REFUND_PERCENT:
            return [_attempt(order, rng, 1, "REFUNDED", start, end)]
        outcome = "FAILED"
    elif status in PAID_ORDER_STATUSES:
        outcome = "PAID"
        if seconds >= 3 and rng.randrange(100) < RETRY_PERCENT:
            # Reserve time for failure, waiting, then successful processing.
            failure = rng.randint(1, min(60, seconds - 2))
            wait = rng.randint(1, min(600, seconds - failure - 1))
            delay = rng.randint(1, min(120, seconds - failure - wait))
            failed_at = start + failure * SECOND
            retry_at = failed_at + wait * SECOND
            paid_at = retry_at + delay * SECOND
            return [
                _attempt(order, rng, 1, "FAILED", start, failed_at),
                _attempt(order, rng, 2, "PAID", retry_at, paid_at),
            ]
    else:
        raise ValueError(f"Unsupported order status: {status}")

    delay = rng.randint(1, min(120, seconds)) if seconds else 0
    return [_attempt(order, rng, 1, outcome, start, start + delay * SECOND)]


def generate_payments(references, seed: int = 42) -> list[dict]:
    """Return payment rows in order and attempt sequence without database I/O."""
    if type(seed) is not int:
        raise TypeError("Seed must be an integer.")
    orders = normalize_payment_references(references)
    payments = []
    for order in orders:
        payments.extend(_for_order(order, seed))
    return payments
