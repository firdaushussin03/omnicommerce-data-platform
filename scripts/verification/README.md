# OmniCommerce — Verification Scripts

This directory contains reusable verification scripts for the OmniCommerce Data Platform. They verify the initial deterministic source-system snapshot through Phase 3.8 (Order Item Generation and Loading).

The scripts are intended for development verification, data profiling, reconciliation and engineering investigation. They are separate from the seeding workflows, automated pytest suites and future Airflow pipelines.

## Prerequisites

- Run commands from the repository root.
- Ensure the project Python dependencies and `.env` configuration are available.
- Start the development databases:

```bash
docker compose up -d --wait
```

Use `.venv/bin/python` directly; virtual environment activation is not required. Do not use Python's `-O` option because some verification scripts use assertions.

## Verification script inventory

| Script | Purpose |
|---|---|
| `01_verify_database_connections.py` | Verify MySQL and PostgreSQL connectivity, database identity and version. |
| `02_profile_customers.py` | Profile customer registration timestamps, monthly distribution and prefix stability. |
| `03_profile_customer_addresses.py` | Generate, validate and profile customer address distributions. |
| `04_reconcile_crm.py` | Compare stored CRM customers and addresses with their generated records. |
| `05_profile_products.py` | Generate and validate products; profile prices, activity status and category prefixes. |
| `06_reconcile_products.py` | Compare all seven stored product fields against the generated dataset. |
| `07_verify_customer_extraction.py` | Extract stored customer references and verify UTC timestamp normalization. |
| `08_profile_orders.py` | Profile deterministic order generation, statuses, monthly distribution and purchasing behaviour. |
| `09_verify_order_generation_validation.py` | Verify order generation and independent validation; measure execution durations. |
| `10_reconcile_orders.py` | Reconcile stored orders and verify referential and temporal integrity. |
| `11_demo_order_batching.py` | Demonstrate list slicing, batch boundaries and partial final batches. |
| `12_verify_order_item_references.py` | Verify order and product reference extraction and temporal eligibility. |
| `13_profile_order_items.py` | Profile deterministic item generation, purchasing distributions, quantities and monetary values. |
| `14_verify_order_item_validation.py` | Independently validate generated order items and compare known snapshot totals. |
| `15_reconcile_order_items.py` | Reconcile all stored item fields, per-order quantities and values, and complete dataset totals. |
| `_common.py` | Shared helper for development database guards, read-only retrieval, reconciliation and engine cleanup. |

## Running verification scripts

Verify database connectivity:

```bash
.venv/bin/python scripts/verification/01_verify_database_connections.py
```

Reconcile the initial CRM and e-commerce datasets:

```bash
.venv/bin/python scripts/verification/04_reconcile_crm.py
.venv/bin/python scripts/verification/06_reconcile_products.py
.venv/bin/python scripts/verification/10_reconcile_orders.py
.venv/bin/python scripts/verification/15_reconcile_order_items.py
```

Run the order item verification workflow:

```bash
.venv/bin/python scripts/verification/12_verify_order_item_references.py
.venv/bin/python scripts/verification/13_profile_order_items.py
.venv/bin/python scripts/verification/14_verify_order_item_validation.py
.venv/bin/python scripts/verification/15_reconcile_order_items.py
```

These scripts do not insert, update or delete source business records.

## Expected initial source snapshot

Baseline verified on 14 December 2026 using seed 42.

| Source | Table | Expected records |
|---|---|---:|
| MySQL | `customers` | 10,000 |
| MySQL | `customer_addresses` | 12,000 |
| PostgreSQL | `products` | 1,000 |
| PostgreSQL | `orders` | 100,000 |
| PostgreSQL | `order_items` | 245,070 |
| PostgreSQL | `payments` | 0 |
| | **Total** | **368,070** |

### Customer and product profile

| Metric | Expected value |
|---|---:|
| Purchasing customers | 7,998 |
| Customers without orders | 2,002 |
| Active products | 950 |
| Inactive products | 50 |

### Order item and financial profile

| Metric | Expected value |
|---|---:|
| Orders with items | 100,000 |
| Purchased products | 950 |
| Order item lines | 245,070 |
| Total purchased units | 347,701 |
| Average item lines per order | 2.4507 |
| Total order value (all statuses) | RM 43,510,455.90 |
| Delivered merchandise value | RM 39,328,750.37 |
| Average order value (all statuses) | RM 435.10 |

Order value includes all order statuses, including cancelled orders. It is not collected payment value or recognized revenue.

## Expected reconciliation results

| Check | Expected result |
|---|---:|
| Missing records | 0 |
| Unexpected records | 0 |
| Mismatched records | 0 |
| Duplicate stored item IDs | 0 |
| Orphan order and product references | 0 |
| Duplicate order-product pairs | 0 |
| Orders without items | 0 |
| Invalid quantities and prices | 0 |
| Purchases before product creation | 0 |
| Initial catalog price mismatches | 0 |
| Mismatched order totals | 0 |
| Monetary difference | RM 0.00 |

## Related SQL verification and documentation

Permanent SQL verification scripts are maintained in `sql/mysql/validation/` and `sql/postgresql/validation/`.

| PostgreSQL file | Purpose |
|---|---|
| `05_inspect_order_item_sources.sql` | Inspect parent populations, temporal eligibility and the initial order item schema. |
| `06_verify_order_items.sql` | Verify stored integrity, distributions, monetary totals and index storage. |
| `07_compare_order_item_indexes.sql` | Compare baseline and experimental indexes using repeated query measurements. |

Run the read-only SQL verification against the development database:

```bash
docker compose exec -T ecommerce_db \
  psql -U ecommerce_user \
  -d omnicommerce_ecommerce \
  -v ON_ERROR_STOP=1 \
  -P pager=off \
  < sql/postgresql/validation/06_verify_order_items.sql
```

The index benchmark requires the original primary-key-only baseline and is not intended to run against the current indexed development table. Do not drop permanent indexes just to rerun it.

See [Order seed verification](../../docs/order_seed_verification.md) and [Order item seed verification](../../docs/order_item_seed_verification.md) for detailed implementation, measurements and engineering decisions.

## Scope and limitations

- These scripts verify the initial deterministic synthetic snapshot, not an evolving production dataset. Legitimate updates, CDC events, new records or changed generator inputs can invalidate the fixed expectations.
- Initial catalog price and activity checks apply to the initial snapshot. Historical transactions should retain their original prices after legitimate catalog changes.
- Do not delete or overwrite valid records merely to make historical reconciliation checks pass.
- Avoid concurrent writes during cross-database reconciliation; MySQL and PostgreSQL are not read under a distributed atomic snapshot.
- The scripts materialize complete datasets in memory and are not intended for unbounded production workloads.
- Execution durations vary with hardware, caching and database activity. Timings are not correctness requirements.
- Scripts 01–06 were reconstructed from earlier verification work; scripts 07–11 were adapted from earlier implementation and learning exercises. Scripts 12–15 were introduced during Phase 3.8. These are maintained verification utilities, not a verbatim archive of all historical commands.
