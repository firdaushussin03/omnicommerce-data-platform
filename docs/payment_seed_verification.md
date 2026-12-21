# Payment seed verification

**OmniCommerce Data Platform · Phase 3.9 · 22 December 2026 (Malaysia time)**

The development load stored **104,757 payment attempts for 100,000 orders**.
A second run inserted zero attempts. After the permanent indexes were installed,
all 104,757 stored attempts and all 100,000 order summaries still matched the
expected data. The net payment difference was **RM 0.00**.

## 1. Scope and inputs

This report covers the initial synthetic PostgreSQL payment snapshot. The
generator uses seed 42 and a UTC cutoff of 1 December 2026 at 00:00, exclusive.
The source contains the latest state of each attempt. A retry receives its own
payment ID.

| Input | Verified population |
|---|---:|
| CRM customers extracted | 10,000 |
| Products | 1,000 |
| Orders | 100,000 |
| Item lines | 245,070 |
| Units | 347,701 |
| Merchandise across all order statuses | RM 43,510,455.90 |

Read the [generation rules](payment_generation_rules.md) for the payment model
and [seeding guide](payment_seeding.md) for the development write command.
The [verification inventory](../scripts/verification/README.md) covers the
read-only checks.

## 2. Load and rerun

The first run started with populated parent tables and an empty payments table.
Both executions used the same inputs and a batch size of 1,000. Each skipped
1,000 products, 100,000 orders and 245,070 item lines.

| Measurement | First load | Identical rerun |
|---|---:|---:|
| Attempts generated | 104,757 | 104,757 |
| Attempts inserted | 104,757 | 0 |
| Attempts skipped | 0 | 104,757 |
| Attempts stored | 104,757 | 104,757 |
| Net paid | RM 41,031,813.04 | RM 41,031,813.04 |
| Payment loading | 6.8089 s | 3.9715 s |
| Workflow before cleanup | 24.1353 s | 19.1476 s |

The payment loader processes 104 batches of 1,000 and a final batch of 757.
It validates the attempts, locks and rechecks the baskets, compares existing
records, inserts missing attempts and verifies stored fields before commit.
A conflict rolls back all payment batches. Earlier product, order and item
transactions remain committed.

The rerun demonstrates idempotency for this input. It regenerates and compares
the full population on each run. Incremental extraction and change capture
remain separate work.

## 3. Reconcile the financial totals

### Retry example

The basket for `ORD000007` was RM 6.14. The two stored attempts show why
summing every payment amount overstates collections.

| Payment ID | Method | Status | Attempted (RM) | Net paid (RM) |
|---|---|---|---:|---:|
| PAY00000701 | EWALLET | FAILED | 6.14 | 0.00 |
| PAY00000702 | FPX | PAID | 6.14 | 6.14 |
| **Order total** | | | **12.28** | **6.14** |

Across the dataset, 95,243 orders had one attempt and 4,757 had two.
Retries added RM 2,041,324.58 to the attempted amount. Of the 7,793 failed
attempts, 4,757 preceded successful retries and 3,036 belonged to cancelled
orders. The other 2,053 cancelled orders received full refunds.

### Stored attempt states

| State | Attempts | Face value (RM) | Net paid (RM) |
|---|---:|---:|---:|
| PAID | 94,364 | 41,031,813.04 | 41,031,813.04 |
| FAILED | 7,793 | 3,378,816.99 | 0.00 |
| REFUNDED | 2,053 | 900,931.25 | 0.00 |
| PENDING | 547 | 240,219.20 | 0.00 |
| **Total** | **104,757** | **45,551,780.48** | **41,031,813.04** |

The method counts were 34,852 CARD, 35,094 EWALLET and 34,811 FPX.

### Two independent calculations

1. **From payment states.** Gross captured includes paid and refunded attempts.
   RM 41,932,744.29 less RM 900,931.25 in full refunds gives RM 41,031,813.04.
2. **From order baskets.** DELIVERED (RM 39,328,750.37), SHIPPED
   (RM 1,291,474.00) and CONFIRMED (RM 411,588.67) sum to RM 41,031,813.04.

The difference between the two calculations was RM 0.00. The SQL checks
aggregate items and attempts separately by order before joining them. This
prevents multiple item lines from multiplying payment amounts.

## 4. Verification evidence

| Check | Observed result |
|---|---|
| Payment reconciliation before loading | FAIL as expected, 104,757 missing attempts and 100,000 missing order groups |
| Payment reconciliation after loading | 9 of 9 passed, 104,757 identical attempts and 100,000 matching groups |
| Stored payment quality | 15 of 15 GX expectations passed on 104,757 rows |
| Independent PostgreSQL verification | 27 of 27 controls passed |
| Order item reconciliation after payment loading | 9 of 9 passed, 245,070 identical lines and RM 0.00 difference |
| Payment reconciliation after indexing | 9 of 9 passed, zero missing, unexpected or modified attempts |

The original pre-load comparison had zero shared keys. Its field check reported
zero modifications because it compared zero rows. The coverage check exposed
the missing population. See [payment reconciliation](payment_reconciliation.md)
for how to interpret the JSON report.

The following run IDs locate the recorded JSON reports under
`outputs/reconciliation/<run_id>.json` on the machine that performed the runs.
Each subsequent run creates a new ID.

| Stage | Run ID | Duration |
|---|---|---:|
| Payments before load | `bf30a2a2f63e40abb5dc04652f099c43` | 3.8610 s |
| Payments after load | `cdebdc60cf824239828e41b67139054b` | 7.3037 s |
| Order items after load | `0773479d0a0540b3bbf2ffec47aad580` | 6.5051 s |
| Payments after indexing | `a8a17aa132b54910b7333f2333fda5bc` | 8.6235 s |

## 5. Why the project retained two indexes

PostgreSQL 17.11 used 8,192-byte blocks and 4 MB of work memory. The benchmark
ran three queries in each configuration, with one warm-up and five measured
executions per query. The results below are median server execution times.
Each configuration returned 2, 50 and 100,000 rows for A, B and C respectively.

| Query | Primary key only | Add order index | Both indexes |
|---|---:|---:|---:|
| A. History for ORD000007 | 7.652 ms | 0.008 ms | 0.019 ms |
| B. Oldest 50 pending attempts | 5.885 ms | 5.230 ms | 0.018 ms |
| C. Full reconciliation aggregation | 147.070 ms | 115.792 ms | 114.394 ms |

| Query | Average shared blocks, baseline → both | What changed |
|---|---|---|
| A | 1,122 → 4 | The order index found two attempts. PostgreSQL still sorted them by payment ID. |
| B | 1,122 → 52 | The partial index supplied pending rows in the required order. The limit stopped the scan at 50. |
| C | 1,122 → 1,518 | Ordered input removed a separate sort. Average temporary block writes fell from 415 to zero. |

The baseline and both-index medians for C differ by 32.676 ms, about 22.2%.
More shared buffer accesses can accompany a faster plan when the database
avoids sorting. The two indexed C plans used the same order index. The small
difference between their medians gives no evidence that the pending index
accelerated C.

These measurements cover warm queries. They exclude client transfer and the
Python comparison stages. The two full payment reconciliation runs took
7.3037 s and 8.6235 s. Those single runs cannot establish an end-to-end speedup
or regression. Insert and update overhead was outside the benchmark.

## 6. Permanent migration and verification

The benchmark rolled back both experimental indexes. Only `payments_pkey`
remained. The permanent [migration](../sql/postgresql/08_create_payment_indexes.sql)
then committed in test and development. A repeat test migration skipped both
existing names, checked their definitions and committed successfully.

| Installed B-tree index | Key and filter | Size |
|---|---|---:|
| `payments_pkey` | Unique payment_id | 3,248 kB |
| `idx_payments_order` | Non-unique order_id, allowing retries | 3,184 kB |
| `idx_payments_pending_created` | created_at, payment_id for PENDING attempts | 40 kB |

All three indexes were valid and ready. The two new indexes added 3,224 kB.
PostgreSQL reported 8,976 kB for the main table, 6,472 kB for all indexes
and 15 MB for the total relation after rounding.

The [post-migration inspection](../sql/postgresql/validation/11_verify_payment_indexes.sql)
recorded the following single executions. Use the repeated benchmark above
for performance comparisons.

| Query | Observed plan in execution order | Root execution buffers | Time |
|---|---|---|---:|
| A | Order index scan, then quicksort of two rows | 7 hits | 0.052 ms |
| B | Pending index scan, then limit | 50 hits, 2 reads | 0.140 ms |
| C | Order index scan, then GroupAggregate | 1,518 hits | 95.461 ms |

Root buffer counters include child activity. In A, the scan's four hits are
already included in the sort's seven. B read two blocks into PostgreSQL
shared buffers. The operating-system cache may have served those reads.
The estimate of 531 rows describes the unrestricted pending scan. The parent
limit requested 50 of the 547 pending attempts.

## 7. Reproduce the checks

Run from the repository root in WSL. These development checks assume the
initial seed and permanent indexes are already installed.

```bash
docker compose up -d --wait
.venv/bin/python scripts/verification/19_inspect_payment_snapshot.py
PYTHONPATH=src .venv/bin/python -m reconciliation.run_reconciliation --dataset payments
PYTHONPATH=src .venv/bin/python -m validation.runner --dataset payments --source stored
PYTHONPATH=src .venv/bin/python -m reconciliation.run_reconciliation --dataset order_items

docker compose exec -T ecommerce_db \
  psql -U ecommerce_user -d omnicommerce_ecommerce -v ON_ERROR_STOP=1 -P pager=off \
  < sql/postgresql/validation/09_verify_payments.sql

docker compose exec -T ecommerce_db \
  psql -U ecommerce_user -d omnicommerce_ecommerce -v ON_ERROR_STOP=1 -P pager=off \
  < sql/postgresql/validation/11_verify_payment_indexes.sql
```

Review all 27 rows in the SQL checklist. A SQL command can complete while a
control reports FAIL. The earlier benchmark in `10_compare_payment_indexes.sql`
requires the original primary-key-only baseline. Keep the installed indexes.

### Isolated regression tests

The test Compose file mounts migration 08 for new PostgreSQL data directories.
For an existing test volume missing these indexes, apply migration 08 to the
test database before running the suite. Test fixtures can clear test data.

```bash
docker compose -f compose.test.yaml config --quiet
docker compose -f compose.test.yaml up -d --wait
.venv/bin/python -m pytest integration_tests/test_payment_indexes.py -v
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m pytest integration_tests/ -q
```

The recorded full suite passed 645 unit tests and 192 integration tests
(837 tests), with 70 additional subtests. The four index tests are included
in the 192. They check index definitions, retry retrieval and deterministic
ordering when pending attempts share a timestamp. The small fixtures allow
PostgreSQL to choose a sequential scan.

## 8. Limits of the evidence

The checks establish agreement with this deterministic model and its fixed
controls. An external gateway, historical state transitions, partial refunds,
settlement and accounting revenue recognition are outside the model.
Revisit the controls before applying them to a changing source.
