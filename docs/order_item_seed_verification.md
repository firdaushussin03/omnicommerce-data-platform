# Order item generation, loading and verification

**Project:** OmniCommerce Data Platform
**Milestone:** Phase 3.8 — Initial synthetic order items
**Verification date:** 14 December 2026
**Baseline:** seed 42, 1,000 products, 100,000 orders, batch size 1,000

## 1. Purpose and scope

Populate PostgreSQL `public.order_items` from committed order and product references. Each record represents one distinct product line within an order. This establishes the transaction-line dataset required for payment generation and downstream analytics. It is initial source-system seeding, not incremental ingestion or CDC.

## 2. Business rules

- Every order, including cancelled orders, has one to five distinct product lines, subject to available eligible products.
- Item-count weights for 1–5 lines: 20, 35, 30, 10, 5. Quantity weights for 1–4 units: 70, 20, 8, 2.
- Only active products created at or before the order timestamp are eligible.
- Active product popularity segments: high 20% (weight 5), medium 30% (weight 2), standard 50% (weight 1).
- Transaction unit prices use the initial catalog snapshot and Python `Decimal` arithmetic.
- Item IDs are sequential `OIT` identifiers with six digits, up to `OIT999999`. The validator allows unique nonsequential identifiers within that format.
- The same product can appear in multiple orders, but only once within a given order; quantity represents multiple units.

The probability distributions and eligibility rules are synthetic assumptions, not market research. Historical price and activity checks apply only to this initial snapshot.

## 3. Implementation

| Module | Responsibility |
|---|---|
| `src/extract_order_item_references.py` | Read and normalize committed order and product references in a repeatable-read, read-only transaction |
| `src/generate_order_items.py` | Deterministic weighted sampling without replacement; cumulative weights and binary search for temporal eligibility |
| `src/validate_order_items.py` | Validate fields, identifiers, references, prices, quantities, uniqueness and order coverage |
| `src/load_order_items.py` | Validate, lock tables, compare stored parent references, insert missing records, reject conflicts and reconcile before commit |
| `src/seed_order_items.py` | Coordinate extraction, generation, loading and execution metrics |
| `src/seed_ecommerce.py` | Guard database targets and orchestrate products, orders and optional order items |

The loader processes batches in one transaction. Identical existing records are skipped; conflicting records and unexpected existing identifiers cause rejection. Parent and target table locks protect the controlled seeding snapshot. Batch reconciliation compares every field; final SQL totals independently verify record count, quantities and monetary value. A failure rolls back new item writes but not earlier committed product or order stages.

Generation is independent of database loading and preserves prefixes when sequential parent order IDs are appended with unchanged catalog, seed and generator. The orchestrator prevents catalog expansion after items exist. Order-only mode remains available and can temporarily leave newly added orders without items.

## 4. Reproduce the initial snapshot

Run from the repository root in WSL, with project dependencies and the correct local `.env` already configured. No virtual environment activation is required.

```bash
docker compose up -d --wait
.venv/bin/python src/seed_ecommerce.py \
  --product-count 1000 \
  --order-count 100000 \
  --include-order-items \
  --batch-size 1000 \
  --seed 42 \
  --target development
```

This is a write-capable seed command. Use only for the unchanged initial synthetic dataset. Do not rerun it as a recovery mechanism for legitimate operational changes.

| Dataset | Initial inserted | Initial skipped | Identical rerun inserted | Identical rerun skipped |
|---|---:|---:|---:|---:|
| Products | 0 | 1,000 | 0 | 1,000 |
| Orders | 0 | 100,000 | 0 | 100,000 |
| Order items | 245,070 | 0 | 0 | 245,070 |

The initial load processed 246 item batches (245 full batches and a final batch of 70).

| Measured stage | Initial load (s) | Identical rerun (s) |
|---|---:|---:|
| Item reference extraction | 0.5562 | 0.3692 |
| Item generation | 1.0858 | 0.9684 |
| Item loading | 12.5279 | 7.1394 |
| Total measured stages | 17.3814 | 12.9142 |
| Workflow before engine cleanup | 17.9409 | 13.4256 |

Item-loading time includes validation, locking, reference checks, reconciliation and transaction completion; it is not pure INSERT time. These runs preceded the permanent order-item indexes and do not measure their write overhead.

## 5. Verified population and monetary profile

| Metric | Verified result |
|---|---:|
| Parent orders | 100,000 |
| Parent products | 1,000 |
| Active purchased products | 950 |
| Item records | 245,070 |
| Unique item IDs | 245,070 |
| First / last item ID | OIT000001 / OIT245070 |
| Purchased units | 347,701 |
| Average items per order | 2.4507 |
| Average units per item | 1.4188 |
| Total order value (all statuses) | RM 43,510,455.90 |
| Average order value | RM 435.10 |
| Minimum / maximum order value | RM 2.37 / RM 8,816.43 |

| Lines per order | Orders |
|---:|---:|
| 1 | 20,224 |
| 2 | 34,602 |
| 3 | 30,122 |
| 4 | 9,984 |
| 5 | 5,068 |

| Quantity per line | Item lines | Units |
|---:|---:|---:|
| 1 | 171,852 | 171,852 |
| 2 | 48,681 | 97,362 |
| 3 | 19,661 | 58,983 |
| 4 | 4,876 | 19,504 |
| Total | 245,070 | 347,701 |

| Popularity | Active products | Item lines |
|---|---:|---:|
| High | 190 | 116,557 |
| Medium | 285 | 69,923 |
| Standard | 475 | 58,590 |

### Transaction value by order status

| Status | Orders | Item lines | Units | Order value (RM) |
|---|---:|---:|---:|---:|
| DELIVERED | 90,429 | 221,755 | 314,545 | 39,328,750.37 |
| CANCELLED | 5,089 | 12,396 | 17,674 | 2,238,423.66 |
| SHIPPED | 3,027 | 7,354 | 10,459 | 1,291,474.00 |
| CONFIRMED | 908 | 2,225 | 3,151 | 411,588.67 |
| PENDING | 547 | 1,340 | 1,872 | 240,219.20 |
| Total | 100,000 | 245,070 | 347,701 | 43,510,455.90 |

Non-cancelled order value is RM 41,272,032.24. These are merchandise transaction values, not collected revenue. Payment attempts and refunds have not yet been generated.

### Example: ORD000001

| Item | Product | Quantity | Unit price (RM) |
|---|---|---:|---:|
| OIT000001 | PROD00912 | 1 | 80.20 |
| OIT000002 | PROD00723 | 1 | 543.88 |
| OIT000003 | PROD00388 | 1 | 73.72 |

Order value = RM 697.80. Both Python and PostgreSQL independently calculate three lines, three units and the same value.

## 6. Reconciliation and data quality

```bash
.venv/bin/python scripts/verification/15_reconcile_order_items.py

docker compose exec -T ecommerce_db \
  psql -U ecommerce_user -d omnicommerce_ecommerce \
  -v ON_ERROR_STOP=1 -P pager=off \
  < sql/postgresql/validation/06_verify_order_items.sql
```

Python regenerates the expected item population from the stored parent reference snapshot and compares every field with the stored items. SQL order-level aggregates are compared to independently calculated Python aggregates. All PostgreSQL reads in the Python reconciliation share one repeatable-read, read-only snapshot.

Verified before and after the index migration:

- Zero missing, unexpected, mismatched or duplicate item IDs.
- Zero missing, unexpected or mismatched order totals across 100,000 orders.
- Zero invalid item IDs, quantities, prices, orphan references, inactive-product purchases, temporal violations and initial catalog-price mismatches.
- Zero duplicate order-product pairs, orders without items or orders exceeding five lines.
- Exact quantity and monetary totals; monetary difference RM 0.00.

Python reconciliation duration: 5.7693 s before migration and 5.1477 s after migration (single observations, not a controlled timing comparison).

The SQL verification reports quality metrics; the Python reconciliation raises an exception on detected mismatches. Regeneration is a snapshot-specific check, not an independent record of real-world purchase intent.

## 7. Index experiment and migration

The controlled experiment in `sql/postgresql/validation/07_compare_order_item_indexes.sql` compared the original primary-key-only configuration against both candidate indexes together. Each of three queries used one warm-up and five measured executions per configuration (30 measured runs, six warm-ups). `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON)` collected timing, cardinality and buffer data. All measured shared reads were zero. Experimental indexes were rolled back and business totals rechecked.

| Query | Baseline median (ms) | Candidate median (ms) | Approx. speedup | Baseline / candidate shared buffers |
|---|---:|---:|---:|---:|
| A: one order's items, sorted by product | 10.723 | 0.007 | 1,532x | 2,328 / 4 |
| B: aggregate one product's purchases | 10.757 | 0.739 | 14.56x | 2,291 / 587 |
| C: aggregate all order values | 224.557 | 118.028 | 1.90x | 2,291 / 5,463 |

Returned cardinalities remained 3, 1 and 100,000 respectively. Query B returns one aggregate row from 679 matching item lines.

Permanent migration: `sql/postgresql/07_create_order_item_indexes.sql`.

| Object | Definition |
|---|---|
| `order_items_pkey` | Primary key (`order_item_id`) |
| `uq_order_items_order_product` | Unique constraint (`order_id`, `product_id`) and supporting B-tree |
| `idx_order_items_product` | B-tree (`product_id`) |

The migration was applied to the test database first, followed by regression tests, then to development. It is a one-time transactional migration; do not rerun against an already migrated schema. No separate `order_id` index was added because the composite index has that leading column.

Post-migration plans confirmed index scan for A, bitmap index/heap scan for B, and index scan with GroupAggregate for C. Detailed Query C plans before and after the permanent migration showed:

| Metric | Before | After |
|---|---|---|
| Aggregation | HashAggregate | GroupAggregate |
| Access | Seq Scan | Index Scan |
| Rows processed / output groups | 245,070 / 100,000 | 245,070 / 100,000 |
| Hash batches | 21 | Not applicable |
| Hash memory usage | 8,249 kB | Not reported |
| Temporary disk usage | 11,144 kB | None reported |
| Temporary blocks read / written | 1,332 / 2,444 | 0 reported / 0 reported |
| Shared hits / reads | 2,291 / 0 | 4,256 / 1,207 |
| Execution time (single run) | 406.530 ms | 249.128 ms |

The ordered index input permits streaming group aggregation and avoids the observed hash spill. The detailed plans have different instrumentation and cache conditions from the controlled benchmark; do not substitute these single-run timings for benchmark medians.

Storage: 18 MB heap before and after; indexes increased from 7,568 kB to approximately 19 MB; total relation size increased from approximately 25 MB to 37 MB. The candidate indexes occupied 9,736 kB and 1,784 kB (11,520 kB combined). No production concurrency, cold-cache or write-maintenance benchmark has been established. The very small indexed timing for Query A makes the speedup ratio sensitive to measurement variation.

## 8. Automated tests

```bash
docker compose -f compose.test.yaml up -d --wait
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m pytest integration_tests/ -q
```

| Test area | New cases |
|---|---:|
| Reference normalization (unit) | 46 |
| Generator (unit) | 38 |
| Validator (unit) | 66 |
| Reference extraction (integration) | 4 |
| Loader (integration, including new database constraints) | 29 |
| End-to-end workflow (integration) | 7 |
| Main orchestrator and CLI (integration) | 11 |
| Total new cases | 201 |

Final local results: 460 unit tests and 147 integration tests passed (607 total). Tests cover deterministic behaviour, temporal integrity, exact Decimal values, conflicts, rollback, stale references, population expansion and shrink protection, CLI dependencies, target safeguards and database-level composite uniqueness (SQLSTATE 23505).

## 9. Verification inventory and operational boundaries

| File | Purpose |
|---|---|
| `scripts/verification/12_verify_order_item_references.py` | Verify reference counts and temporal eligibility |
| `scripts/verification/13_profile_order_items.py` | Profile generated items, distribution, values and prefix stability |
| `scripts/verification/14_verify_order_item_validation.py` | Validate generated snapshot and exact totals |
| `scripts/verification/15_reconcile_order_items.py` | Full-field and per-order financial reconciliation |
| `sql/postgresql/validation/05_inspect_order_item_sources.sql` | Inspect parent populations and schema |
| `sql/postgresql/validation/06_verify_order_items.sql` | Inspect persisted integrity, financial totals and storage |
| `sql/postgresql/validation/07_compare_order_item_indexes.sql` | Rollback-only index experiment; requires primary-key-only baseline |

The benchmark must not be rerun against the now-indexed development table; use an isolated benchmark environment with the original baseline if needed. Do not drop permanent indexes or reset persistent volumes to rerun it.

Test Compose initialization must mount the new migration after `06_create_order_indexes.sql` for fresh test volumes. Existing volumes require explicit migrations. The development Compose setup shown during this milestone does not use those initialization mounts; follow the established manual schema setup for a fresh development database.

The initial seed workflow materializes complete populations in Python memory and uses restrictive table locks. It is not a production ingestion design. Later legitimate changes to the product catalog, prices, order statuses and transaction history can invalidate deterministic snapshot checks. Do not overwrite operational data just to make baseline checks pass.

## 10. Milestone handoff

| Source table | Stored records |
|---|---:|
| MySQL customers | 10,000 |
| MySQL customer_addresses | 12,000 |
| PostgreSQL products | 1,000 |
| PostgreSQL orders | 100,000 |
| PostgreSQL order_items | 245,070 |
| PostgreSQL payments | 0 |
| Total | 368,070 |

Next milestone: Phase 3.9 — Payment Generation and Loading. Extract order references and aggregate merchandise values at order grain. Define payment attempts, successful payments, failure/retry and refund rules before implementing the generator. Preserve financial consistency without equating attempted payment value or merchandise value with collected revenue.
