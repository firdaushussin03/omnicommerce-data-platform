# Source reconciliation and data quality

## What the checks answer

Reconciliation asks whether each stored record matches the record expected
for the initial seed. Great Expectations (GX) checks values in a single dataset.
A product can pass a nonnegative price check and still be one sen too expensive.
The field comparison catches that difference.

| Dataset | Seed rows | GX checks | Additional seed validation |
|---|---:|---:|---|
| customers | 10,000 | 9 | Registration window, IDs and unique emails |
| customer_addresses | 12,000 | 9 | Ownership, customer coverage and valid locations |
| products | 1,000 | 12 | SKU, exact price and catalog rules |
| orders | 100,000 | 9 | CRM references, chronology and status transitions |
| order_items | 245,070 | 10 | Per-order totals, units and merchandise value |
| payments | 104,757 | 15 | Retries, status totals, refunds and net paid |

The initial database snapshot contains 472,827 rows. These counts apply to
seed verification only. A valid future insert can make initial reconciliation
fail. Use the landing checks for changing operational data.

## Run from WSL

Start the development services and ensure the [local accounts](source_systems/source_readiness.md)
are configured. This example checks one table.

```bash
docker compose up -d --wait
PYTHONPATH=src .venv/bin/python -m reconciliation.run_reconciliation --dataset customers
PYTHONPATH=src .venv/bin/python -m validation.runner --dataset customers
```

Replace customers with any table above. GX defaults to stored rows.
Only payments supports an extra in-memory generation mode through
`--source generated`. To run all twelve checks plus source access, schema
verification and regression tests, use the existing command.

```bash
bash scripts/verification/23_check_source_readiness.sh
```

The readiness command stops at the first error. It prints report locations on
success and includes diagnostics on failure. Integration tests reset isolated
test fixtures. The development checks only read data.

| Exit | Meaning | What to inspect |
|---|---|---|
| 0 | PASS | JSON report or GX Data Docs |
| 1 | FAIL | Failed checks, fields and skipped checks |
| 2 | ERROR | Configuration, credentials, extraction or report generation |

JSON reports live in `outputs/reconciliation/`. Modified samples show keys
and changed column names. GX creates separate runs under
`outputs/gx_validation/`. Data Docs can include sample values. Keep these
directories local. A PASS from one command establishes only its own checks.

## How the shared code works

1. The CLI loads a reviewed YAML file from `src/reconciliation/config/`.
   Configuration validates dataset, sources, key, field types, checks and
   business rules against the Python contracts. No SQL comes from YAML.
2. The four original sources use `seed_sources.py`, the existing guarded
   ingestion logins and paged reads. MySQL registration times are restored
   to UTC. The address check reads parent references and addresses in one
   snapshot. Orders use separate CRM and PostgreSQL snapshots, so run the
   seed check while both databases are stable. The existing order item and
   payment adapters retain their guarded PostgreSQL reads and grouped SQL.
3. The generators reproduce seed 42. Expected orders use stored CRM
   references. Expected items and payments depend on their stored parents.
   Run parent checks first to catch changes that affect both sides.
4. The shared engine compares normalized rows by key, counts missing and
   unexpected IDs, and compares each non-key column. It rejects duplicate
   or null keys. Exact Decimal amounts and UTC timestamps are preserved.
   Business validators run in addition to these comparisons.
5. GX uses the same suite factory for stored tables and decoded landing
   batches. Full-file key order checks cover boundaries between GX chunks.
   Dedicated financial checks remain in the item and payment modules.

Scripts 04, 06, 10 and 15 are short compatibility commands. They call the
same CLI. There is no need to run both forms. Existing generation, seeding,
transactional loading, profiling, SQL experiments and migration history
remain separate so they can be reproduced.

## Landing and recovery

Full ingestion compares all six source tables with decoded JSON Lines pages.
Incremental ingestion processes orders and payments. New version 2 reports
require GX evidence for every nonempty dataset in each run. Version 1
full reports retain their original item and payment checks. Version 1
incremental reports retain their payment checks. Existing raw files,
SQLite checkpoints and committed history need no reset. A failed check
blocks publication or advancement of both incremental cursors.

Supplier inventory uses the same normalization and comparison primitives
with its own file contract. See the [full](runbooks/full_database_ingestion.md),
[incremental](runbooks/incremental_database_ingestion.md) and
[inventory](runbooks/supplier_inventory_ingestion.md) runbooks.
The [payment guide](payment_reconciliation.md) explains the money controls.

## Historical order item verification

The following measurements predate the six-table refactor. They document
the earlier order item run.

Verification date: December 16, 2026 (Malaysia time).

| Metric | Result |
|---|---:|
| Parent orders | 100,000 |
| Parent products | 1,000 |
| Expected order items | 245,070 |
| Actual order items | 245,070 |
| Identical records | 245,070 |
| Modified records | 0 |
| Missing records | 0 |
| Unexpected records | 0 |
| Matching order totals | 100,000 |
| Total units | 347,701 |
| Merchandise value (RM) | 43,510,455.90 |
| Monetary difference (RM) | 0.00 |
| Reconciliation checks passed | 9/9 |
| GX Expectations passed | 10/10 |
| Reconciliation duration (seconds) | 7.5857 |
| GX validation duration (seconds) | 2.1446 |
| Unit tests passed | 556 |
| Integration tests passed | 156 |
| Total automated tests passed | 712 |

Both verification workflows returned exit code 0.

The reconciled merchandise value includes all order statuses
and does not represent collected revenue.
