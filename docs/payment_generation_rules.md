# Payment attempts for the initial OmniCommerce snapshot

## Order inputs before the initial load

The development inspection found 100,000 orders, 245,070 item lines,
347,701 units and zero payment rows. Each order has at least one item and
a positive basket value. The range is RM 2.37 to RM 8,816.43.

The source stores one primary key per payment. Multiple payment IDs may
reference one order. PostgreSQL enforces the order reference, positive
amount, method and status. It does not require the amount to equal the
basket, enforce event timing or prevent two paid attempts for an order.
Those checks belong in the payment workflow.

## Implemented initial seed policy

The generator uses the following simulation rules. The reference extractor
reads the order and item tables. Each basket uses the historical item prices.

- One row represents one attempt in its latest state. A retry gets a new
  payment ID. A state change for an existing attempt keeps its ID.
- Create at least one attempt for each order. Allow at most one earlier
  failed attempt before a successful capture when time permits.
- Each attempt covers the full basket. Use exact Decimal amounts in MYR.
  No partial payments, split tenders, fees, taxes or partial refunds.
- Choose CARD, FPX or EWALLET. Derive choices reproducibly from seed 42
  and the order ID. Use stable payment IDs based on order and attempt
  number so a larger population preserves existing attempts.
- Use the UTC cutoff 2026-12-01 00:00:00 exclusive. Supply both timestamps
  explicitly. Database defaults reflect the actual clock at insertion.

| Order status | Final attempt | Possible earlier attempt | Net paid |
| --- | --- | --- | --- |
| DELIVERED, SHIPPED, CONFIRMED | PAID | FAILED | Full basket |
| PENDING | PENDING | None | Zero |
| CANCELLED | FAILED or REFUNDED | None in this model | Zero |

An attempt can move from PENDING to FAILED or PAID. A full refund
transitions PAID to REFUNDED on the same attempt. A refunded amount
stays positive, as required by the table. A snapshot alone cannot prove
which transitions took place. Later change capture can test that history.

Require `order_date <= payment.created_at <= payment.updated_at <= order.updated_at`
and `order.updated_at < cutoff`. The first attempt starts at checkout.
A retry requires at least one second each for failure, waiting and payment
processing. For a pending order, use `order_date` for both payment timestamps. For the
simplified cancelled and refunded case, use order_date for creation
and the cancellation update for the refund. Require a positive window
for that case, otherwise use a failed attempt. This assumes an immediate
full refund at cancellation. The source has no separate capture timestamp.

## Expected values from the parent orders

Each basket is `SUM(quantity * unit_price)` using the prices stored on the
item lines. Aggregate items and payments separately by order_id before
joining. Start from orders and check for missing groups. Also check counts
of successful attempts to catch duplicate captures.

| Initial control | Orders | Basket value (RM) |
| --- | ---: | ---: |
| DELIVERED | 90,429 | 39,328,750.37 |
| SHIPPED | 3,027 | 1,291,474.00 |
| CONFIRMED | 908 | 411,588.67 |
| CANCELLED | 5,089 | 2,238,423.66 |
| PENDING | 547 | 240,219.20 |
| All | 100,000 | 43,510,455.90 |

Under this mapping, exactly 94,364 orders have a PAID attempt.
The corresponding baskets sum to RM 41,031,813.04. The number of retries and
full refunds depends on the generator. See the [verified payment results](payment_seed_verification.md)
for the observed states, attempted value and gross captures.

For this latest-state table with full refunds only, gross captured is the
sum of PAID and REFUNDED amounts. Refunds are the REFUNDED amounts.
Net paid is gross captured minus refunds, equivalent to summing just PAID.
Never subtract REFUNDED a second time. Accounting recognition of revenue
requires additional information.

For ORD000001, RM 80.20 + RM 543.88 + RM 73.72 = RM 697.80.
The recorded seed has one paid attempt for this order. If it had a failed
attempt followed by a successful retry, a raw join of three lines to two
attempts would yield six rows and repeat the paid amount three times.
The recorded retry example is ORD000007.

## Verify references before generating payments

From the repository root in WSL, with the development database running,
run the following commands.

```bash
.venv/bin/python -m pytest tests/test_extract_payment_references.py -v
.venv/bin/python scripts/verification/16_verify_payment_references.py
```

The extractor reads one row per order in one read-only PostgreSQL query.
The left join exposes any missing baskets. The verification script uses the
existing development connection helper and compares the counts and sums
above. It reports exact zero-length windows because hours rounded to two
places can hide a few seconds. These controls apply to the initial snapshot.
Run full-field reconciliation separately to detect offsetting differences.
Use [payment seeding](payment_seeding.md) for the write workflow and
[payment reconciliation](payment_reconciliation.md) to inspect stored attempts.

## Deterministic attempt construction

The generator creates a separate random stream for each seed and order ID.
For example, seed 42 and ORD000007 use the string `42:ORD000007`. A different
input order or a larger population preserves the attempts for unchanged
references under the same generator and seed.

Payment IDs contain `PAY`, the six numeric order digits and a two-digit attempt
number. `PAY00000701` and `PAY00000702` therefore refer to the same order.

- Each attempt draws from CARD, FPX and EWALLET with equal probability.
- Eligible paid orders with at least three seconds available have a 5% retry
  probability. The generator reserves time for failure, waiting and success.
- Cancelled orders with a positive time window have a 40% full-refund
  probability. A zero-length cancellation window yields a failed attempt.
- These probabilities describe individual draws. The observed proportions
  depend on the eligible population and seed.
