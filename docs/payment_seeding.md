# Payment seeding

## Why the order matters

The initial snapshot uses the amount stored on each order item. For ORD000001
the three lines sum to RM 697.80. A change to a quantity could change that
amount. The payment stage reads committed baskets only after the item stage
succeeds. Each payment attempt covers its entire basket.

## Execution order

1. The CLI checks the flags before opening a database connection. Both
   `--order-count` and `--include-order-items` are required for
   `--include-payments`. Omitting the last flag preserves the existing modes.
2. The existing workflow verifies the CRM and e-commerce targets and seeds
   products, orders and order items in separate transactions.
3. `src/seed_payments.py` reads one reference per order and checks the exact
   order ID set against the requested orders. It forwards the workflow seed
   to the deterministic generator.
4. `src/load_payments.py` checks the target and validates attempts. Inside
   the payment transaction it locks the relevant tables, rechecks the
   references, inserts missing attempts and checks every stored row before
   committing. Identical rows are skipped. A conflict rolls back this payment
   transaction, including inserts in earlier batches. Committed parent stages
   remain in place. Investigate a conflict before retrying.
5. The summary shows the loader's results. Run the independent reconciliation
   and Great Expectations commands separately to inspect committed data.

## Tests in the isolated environment

Run these from the repository root. The integration tests use the existing
test fixtures and can clear test data. They target MySQL on port 3308 and
PostgreSQL on port 5440.

```bash
docker compose -f compose.test.yaml up -d --wait
.venv/bin/python src/seed_ecommerce.py --help
.venv/bin/python -m pytest tests/test_seed_payments.py -v
.venv/bin/python -m pytest integration_tests/test_seed_ecommerce_payments.py -v
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m pytest integration_tests/ -q
```

## Initial development load and rerun

The commands below are for a separate development run after tests pass.
The seed command writes to development. The snapshot inspection is read only.
Confirm the existing initial seed has 100,000 orders and 104,757 expected
attempts. An empty payments table is expected before the first load.

```bash
docker compose up -d --wait
.venv/bin/python scripts/verification/19_inspect_payment_snapshot.py
```

Run the following command once. Review the summary, then run the same command
a second time to verify idempotency.

```bash
.venv/bin/python src/seed_ecommerce.py \
  --product-count 1000 --order-count 100000 \
  --include-order-items --include-payments \
  --batch-size 1000 --seed 42 --target development
```

| Expected payment measure | First run from empty | Identical rerun |
| --- | ---: | ---: |
| Inserted | 104,757 | 0 |
| Skipped | 0 | 104,757 |
| Stored | 104,757 | 104,757 |
| Net paid (RM) | 41,031,813.04 | 41,031,813.04 |

The existing products, orders and items should all be skipped. Payment
attempts include 4,757 retries. For ORD000007, two RM 6.14 attempts mean
RM 12.28 attempted and RM 6.14 paid. The failed attempt contributes zero to
net paid. A fully refunded capture also contributes zero to net paid.

## Independent verification after loading

```bash
.venv/bin/python scripts/verification/19_inspect_payment_snapshot.py
PYTHONPATH=src .venv/bin/python -m reconciliation.run_reconciliation --dataset payments
PYTHONPATH=src .venv/bin/python -m validation.runner --dataset payments --source stored
PYTHONPATH=src .venv/bin/python -m reconciliation.run_reconciliation --dataset order_items
```

Expect nine passing payment reconciliation checks, 104,757 identical attempts,
100,000 matching order groups and a net gap of RM 0.00. Verify that stored
payment quality passes all 15 expectations. Order items should still match.
Keep both pre-load and post-load reports for study. These controls describe
the initial seed with seed 42. A different seed or population needs its own
baseline.
