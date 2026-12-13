# Order Seed Verification

## 1. Overview

The OmniCommerce order generation workflow populates the
PostgreSQL e-commerce source database using customer
references extracted from the MySQL CRM database.

The implementation supports deterministic data generation,
business-rule validation, transactional batch loading,
idempotent reruns, population expansion, and cross-database
referential integrity verification.

## 2. Development Environment

| Component | Technology |
|---|---|
| CRM database | MySQL 8.4 |
| E-commerce database | PostgreSQL 17 |
| Programming language | Python 3.12 |
| Database access | SQLAlchemy |
| Infrastructure | Docker Compose |
| Operating environment | Ubuntu on WSL |
| Automated testing | pytest |

Development and integration-test databases are isolated.

## 3. Source Population

| Table | Records |
|---|---:|
| customers | 10,000 |
| customer_addresses | 12,000 |
| products | 1,000 |
| orders | 100,000 |
| order_items | 0 |
| payments | 0 |
| Total | 123,000 |

The order generation workflow uses seed 42.

Customer registration timestamps range from January 2024
through October 2026. Order generation covers January
through November 2026 using UTC timestamps.

The order simulation cutoff is December 1, 2026,
00:00:00 UTC, exclusive.

## 4. Implementation Workflow

1. Extract customer references from MySQL.
2. Generate deterministic synthetic orders.
3. Validate identifiers, timestamps and business rules.
4. Verify existing database populations.
5. Load missing orders in configurable batches.
6. Skip identical existing orders.
7. Reject conflicting existing records.
8. Reconcile stored records before committing.
9. Verify the committed development dataset.

The loader uses a single transaction across all order
batches. A loading failure rolls back new order insertions
performed within that transaction.

Product and order loading use separate transactions.

## 5. Idempotency and Population Expansion

| Execution | Inserted | Skipped | Total |
|---|---:|---:|---:|
| Initial load | 1,000 | 0 | 1,000 |
| Population expansion | 99,000 | 1,000 | 100,000 |
| Identical rerun | 0 | 100,000 | 100,000 |

The requested order count represents the target population,
not the number of additional records.

Existing IDs outside the requested population cause the
seeding workflow to reject the request.

The workflow does not overwrite modified existing orders.

## 6. Order Distribution

| Status | Records | Percentage |
|---|---:|---:|
| DELIVERED | 90,429 | 90.429% |
| CANCELLED | 5,089 | 5.089% |
| SHIPPED | 3,027 | 3.027% |
| CONFIRMED | 908 | 0.908% |
| PENDING | 547 | 0.547% |
| Total | 100,000 | 100% |

## 7. Customer Purchasing Behaviour

| Metric | Result |
|---|---:|
| Total CRM customers | 10,000 |
| Purchasing customers | 7,998 |
| Customers without orders | 2,002 |
| Minimum orders among purchasers | 1 |
| Maximum orders among purchasers | 57 |
| Average orders among purchasers | 12.50 |

Purchasing behaviour is synthetic and generated using
weighted customer selection.

These distributions do not represent observed market data.

## 8. Data Reconciliation

Full-field reconciliation compares the generated order
dataset against committed PostgreSQL records.

| Verification | Result |
|---|---:|
| Expected orders | 100,000 |
| Stored orders | 100,000 |
| Unique order IDs | 100,000 |
| Missing order IDs | 0 |
| Unexpected order IDs | 0 |
| Mismatched orders | 0 |
| Orphan orders | 0 |
| Orders before customer registration | 0 |

All stored orders passed business-rule validation.

Cross-database referential integrity is verified using
customer references extracted from MySQL.

This verification is not a native foreign key spanning
the two database systems.

## 9. Loading Performance

| Execution | Order loading | Workflow duration |
|---|---:|---:|
| Initial 1,000 orders | 0.1358 s | 1.1459 s |
| Expansion to 100,000 | 5.6221 s | 8.1699 s |
| Identical 100,000 rerun | 4.0529 s | 6.7175 s |

The loading-stage measurements include validation,
database queries, comparisons, reconciliation and
transaction management.

These are not isolated INSERT benchmarks.

## 10. PostgreSQL Index Benchmark

Three configurations were evaluated:

- Primary key index only.
- Single-column secondary indexes.
- Composite and partial secondary indexes.

Six queries were executed with one warm-up run and five
recorded runs per configuration.

The benchmark collected 90 recorded measurements.

### Median Execution Time (ms)

| Query | Baseline | Single-column | Composite/partial |
|---|---:|---:|---:|
| Customer history | 5.807 | 0.042 | 0.049 |
| Incremental range | 4.779 | 0.948 | 0.871 |
| Pending orders | 5.368 | 0.117 | 0.183 |
| Delivered orders | 11.850 | 11.093 | 11.699 |
| Latest 10 orders | 5.230 | 0.042 | 0.012 |
| Incremental page | 4.917 | 0.060 | 0.036 |

The composite customer and timestamp indexes eliminated
explicit sorting for the tested limited-result queries.

The delivered-order query retained its sequential scan
under all three configurations.

### Main Index Storage

| Configuration | Storage |
|---|---:|
| Baseline | 3,104 kB |
| Single-column | 6,960 kB |
| Composite/partial | 11,112 kB |

The partial pending-order index occupied 40 kB,
compared with 704 kB for the full status index.

## 11. Permanent Index Selection

| Index | Definition |
|---|---|
| orders_pkey | order_id |
| idx_orders_customer_date | customer_id, order_date DESC |
| idx_orders_updated_id | updated_at, order_id |
| idx_orders_pending | order_id WHERE order_status = 'PENDING' |

The composite indexes support ordered customer history
and timestamp-based incremental extraction.

The partial index supports the pending-order workload
with reduced index coverage and storage requirements.

All four indexes were verified as valid and ready.

The permanent database storage was approximately
19 MB, including 11 MB of index storage.

## 12. Schema Migration

The permanent indexes are defined in:

    sql/postgresql/06_create_order_indexes.sql

Apply this migration once to existing development and
test databases that have not already received it.

For fresh development database initialization, include
this script after the existing table creation scripts:

    01_create_products.sql
    03_create_orders.sql
    04_create_order_items.sql
    05_create_payments.sql
    06_create_order_indexes.sql

Existing Docker database volumes must not be deleted
merely to apply the migration.

## 13. Automated Testing

| Test suite | Passed |
|---|---:|
| Unit tests | 310 |
| Integration tests | 96 |
| Total | 406 |

Both suites passed after applying the index migration
to the test database.

## 14. Reproduction

Run from the project root.

### Seed Products and Orders

```bash
.venv/bin/python src/seed_ecommerce.py \
  --product-count 1000 \
  --order-count 100000 \
  --batch-size 1000 \
  --seed 42 \
  --target development
```

### SQL Verification

```bash
docker compose exec -T ecommerce_db \
  psql -U ecommerce_user \
  -d omnicommerce_ecommerce \
  -v ON_ERROR_STOP=1 \
  < sql/postgresql/validation/02_verify_orders.sql
```

### Full Order Reconciliation

```bash
.venv/bin/python scripts/verification/10_reconcile_orders.py
```

### Automated Tests

```bash
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m pytest integration_tests/ -q
```

## 15. Benchmark Scripts

The following scripts preserve the optimization
experiments:

    sql/postgresql/validation/03_inspect_order_query_plans.sql
    sql/postgresql/validation/04_compare_order_indexes.sql

Both experiments use transactional index creation
and rollback.

The comparison benchmark requires a database containing
the original 100,000-order dataset without secondary
indexes.

After permanent index installation, reproduce the
baseline experiment in an appropriately prepared isolated
database rather than removing development indexes.

## 16. Limitations

- Performance measurements represent a local synthetic
  workload and are not production guarantees.
- Index maintenance overhead during frequent writes
  has not been independently benchmarked.
- Cold-cache performance has not been measured.
- The permanent index verification selected the expected
  execution plans but produced higher single-run timings
  than the repeated benchmark.
- Order generation is deterministic synthetic seeding,
  not watermark-based incremental ingestion.
- Existing modified orders are rejected rather than
  updated by the seed loader.
- Initial snapshot reconciliation must be adapted when
  legitimate operational changes are introduced.
- Concurrent source modifications are outside the
  current verification assumptions.
- CDC and incremental ingestion will be implemented
  in subsequent project phases.