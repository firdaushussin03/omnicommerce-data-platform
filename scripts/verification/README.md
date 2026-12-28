# OmniCommerce — Verification Scripts

Use these commands from the WSL project root. The six database tables share
one [reconciliation and quality framework](../../docs/reconciliation_and_data_quality.md).
Scripts 04, 06, 10 and 15 forward to it. Each dataset produces a separate JSON
report. Script 04 runs both CRM comparisons.

## Check all six source tables

Start the development services, then run the existing readiness script.
It also starts the isolated test databases and runs both test suites.
The four newly migrated datasets require the private ingestion login files
described in [source readiness](../../docs/source_systems/source_readiness.md).

```bash
docker compose up -d --wait
bash scripts/verification/23_check_source_readiness.sh
```

For a single dataset, use the module commands below with customers,
customer_addresses, products, orders, order_items or payments.

## Verify an existing payment load

Run the following commands from the repository root in WSL. Use the project
virtual environment with dependencies installed and the development `.env`
configured. Keep Python assertions enabled by omitting `-O`.

```bash
docker compose up -d --wait
.venv/bin/python scripts/verification/01_verify_database_connections.py
.venv/bin/python scripts/verification/19_inspect_payment_snapshot.py
PYTHONPATH=src .venv/bin/python -m reconciliation.run_reconciliation --dataset payments
PYTHONPATH=src .venv/bin/python -m validation.runner --dataset payments --source stored
```

Check each command's result before continuing. Script 19 prints counts and net
payments. The reconciliation CLI compares all six non-key fields for every
shared payment ID and checks for missing and unexpected records. Great
Expectations (GX) validates the selected dataset against its quality rules.

For the initial load, expect 104,757 identical attempts, 100,000 matching order
groups, an RM 0.00 net difference, nine passing reconciliation checks and 15
passing GX expectations. Run `echo $?` immediately after either CLI to inspect
its exit code. Code 0 means pass, 1 means a data check failed and 2 means a
configuration or execution error.

The reconciliation CLI prints the JSON report path under
`outputs/reconciliation/`. The GX runner prints the Data Docs path under
`outputs/gx_validation/`. Each invocation creates a separate report.

## Verification script inventory

| Script | Purpose |
|---|---|
| `01_verify_database_connections.py` | Verify MySQL and PostgreSQL connectivity, database identity and version. |
| `02_profile_customers.py` | Profile customer registration timestamps, monthly distribution and prefix stability. |
| `03_profile_customer_addresses.py` | Generate, validate and profile customer address distributions. |
| `04_reconcile_crm.py` | Compare stored CRM customers and addresses with their generated records. |
| `05_profile_products.py` | Generate and validate products, then profile prices, activity and category prefixes. |
| `06_reconcile_products.py` | Compare all seven stored product fields with the generated dataset. |
| `07_verify_customer_extraction.py` | Extract stored customer references and verify UTC timestamp normalization. |
| `08_profile_orders.py` | Profile deterministic order generation, statuses, monthly distribution and purchasing behaviour. |
| `09_verify_order_generation_validation.py` | Verify order generation and independent validation and measure execution times. |
| `10_reconcile_orders.py` | Reconcile stored orders and check customer references and chronology. |
| `11_demo_order_batching.py` | Demonstrate list slicing, batch boundaries and partial final batches. |
| `12_verify_order_item_references.py` | Check order and product references and temporal eligibility. |
| `13_profile_order_items.py` | Profile generated item lines, product demand, quantities and monetary values. |
| `14_verify_order_item_validation.py` | Independently validate generated order items and check snapshot totals. |
| `15_reconcile_order_items.py` | Compare stored item fields, per-order quantities and values, and dataset totals. |
| `16_verify_payment_references.py` | Check order baskets, status totals and orders with identical creation and update times. |
| `17_profile_payments.py` | Generate attempts in memory and inspect retries, payment methods, states and monetary totals. |
| `18_validate_generated_payments.py` | Run lifecycle rules, initial financial controls and 15 GX expectations against generated attempts. |
| `19_inspect_payment_snapshot.py` | Read committed baskets, attempts and SQL order totals in one snapshot. Compare counts and net paid. |
| `_common.py` | Share development database guards, read-only retrieval and CLI forwarding. |

## Investigate a discrepancy

Work from the parent records towards the affected dataset. These verification
commands leave the source business records unchanged.

### CRM, products and orders

```bash
.venv/bin/python scripts/verification/04_reconcile_crm.py
.venv/bin/python scripts/verification/06_reconcile_products.py
.venv/bin/python scripts/verification/10_reconcile_orders.py
```

### Order items

```bash
.venv/bin/python scripts/verification/12_verify_order_item_references.py
.venv/bin/python scripts/verification/13_profile_order_items.py
.venv/bin/python scripts/verification/14_verify_order_item_validation.py
.venv/bin/python scripts/verification/15_reconcile_order_items.py
PYTHONPATH=src .venv/bin/python -m reconciliation.run_reconciliation --dataset order_items
PYTHONPATH=src .venv/bin/python -m validation.runner --dataset order_items
```

Script 15 and the order_items module command run the same checks. Choose one.

### Payments

```bash
.venv/bin/python scripts/verification/16_verify_payment_references.py
.venv/bin/python scripts/verification/17_profile_payments.py
.venv/bin/python scripts/verification/18_validate_generated_payments.py
.venv/bin/python scripts/verification/19_inspect_payment_snapshot.py
PYTHONPATH=src .venv/bin/python -m validation.runner --dataset payments --source generated
```

Scripts 16–18 can run before the payment load once order baskets exist.
Script 19 can inspect an empty payment table. If generation succeeds while
stored reconciliation fails, use the missing, unexpected and modified samples
in the JSON report to locate the affected payment IDs. See the
[payment reconciliation guide](../../docs/payment_reconciliation.md).

## Initial source snapshot

Seed 42. The order-item baseline was verified on 14 December 2026. Payment
loading and permanent index verification followed on 22 December 2026
(Malaysia time).

| Source | Table | Records |
|---|---|---:|
| MySQL | `customers` | 10,000 |
| MySQL | `customer_addresses` | 12,000 |
| PostgreSQL | `products` | 1,000 |
| PostgreSQL | `orders` | 100,000 |
| PostgreSQL | `order_items` | 245,070 |
| PostgreSQL | `payments` | 104,757 |
| | **Total rows across six tables** | **472,827** |

### Customer, product and order profile

| Metric | Expected value |
|---|---:|
| Purchasing customers | 7,998 |
| Customers without orders | 2,002 |
| Active products | 950 |
| Inactive products | 50 |
| Orders with items | 100,000 |
| Purchased products | 950 |
| Order item lines | 245,070 |
| Total purchased units | 347,701 |
| Average item lines per order | 2.4507 |
| Total order value across all statuses | RM 43,510,455.90 |
| Delivered merchandise value | RM 39,328,750.37 |
| Average order value across all statuses | RM 435.10 |

### Payment profile

| Metric | Expected value |
|---|---:|
| Orders covered | 100,000 |
| Orders with a retry | 4,757 |
| Paid attempts | 94,364 |
| Failed attempts | 7,793 |
| Refunded attempts | 2,053 |
| Pending attempts | 547 |
| Attempted value | RM 45,551,780.48 |
| Gross captured | RM 41,932,744.29 |
| Full refunds | RM 900,931.25 |
| Net paid | RM 41,031,813.04 |

Each payment row represents an attempt. Retrying repeats the basket amount.
Order value includes cancellations and pending orders. Revenue recognition
falls outside the payment snapshot.

## Expected reconciliation results

| Check | Expected result |
|---|---:|
| Missing, unexpected or modified records | 0 each |
| Duplicate stored item or payment IDs | 0 |
| Orphan order or product references | 0 |
| Duplicate order-product pairs | 0 |
| Orders without items or payment attempts | 0 |
| Invalid quantities or prices | 0 |
| Purchases before product creation | 0 |
| Initial catalog price mismatches | 0 |
| Invalid payment times or attempt sequences | 0 |
| Orders paid twice | 0 |
| Orders with mismatched totals | 0 |
| Monetary difference | RM 0.00 |

## SQL verification

SQL checks live in `sql/mysql/validation/` and `sql/postgresql/validation/`.

| PostgreSQL file | Purpose |
|---|---|
| `05_inspect_order_item_sources.sql` | Inspect parent populations, temporal eligibility and item schema. |
| `06_verify_order_items.sql` | Verify stored item integrity, distributions, monetary totals and index storage. |
| `07_compare_order_item_indexes.sql` | Benchmark trial indexes against the original item table. |
| `08_inspect_payment_sources.sql` | Inspect the order baskets and payment schema. |
| `09_verify_payments.sql` | Check the payment population, attempt sequences and financial controls. Review all 27 result rows. |
| `10_compare_payment_indexes.sql` | Benchmark three queries under three index configurations. |
| `11_verify_payment_indexes.sql` | Inspect installed indexes, execution plans and payment controls after migration. |

Run these read-only checks on the indexed development database.

```bash
docker compose exec -T ecommerce_db \
  psql -U ecommerce_user -d omnicommerce_ecommerce -v ON_ERROR_STOP=1 -P pager=off \
  < sql/postgresql/validation/06_verify_order_items.sql

docker compose exec -T ecommerce_db \
  psql -U ecommerce_user -d omnicommerce_ecommerce -v ON_ERROR_STOP=1 -P pager=off \
  < sql/postgresql/validation/09_verify_payments.sql

docker compose exec -T ecommerce_db \
  psql -U ecommerce_user -d omnicommerce_ecommerce -v ON_ERROR_STOP=1 -P pager=off \
  < sql/postgresql/validation/11_verify_payment_indexes.sql
```

The benchmark scripts 07 and 10 require a primary-key-only baseline. They
create experimental indexes inside a transaction and roll them back.
Keep the permanent indexes in place. Use the recorded benchmark results
for comparison on an already indexed database.

## Scope and limitations

- The fixed controls describe the initial synthetic snapshot. Investigate legitimate updates, new records and generator changes before revising the baseline. Preserve valid records during investigation.
- Initial catalog prices and activity describe the seed date. Historical transactions retain their original prices after catalog changes.
- Avoid concurrent writes during cross-database checks. MySQL and PostgreSQL use separate transactions.
- Full comparisons materialize bounded datasets in memory. Timings depend on the machine, cache and concurrent activity.
- Scripts 01–06 were reconstructed from earlier verification work. Scripts 07–11 adapt implementation and learning exercises. Scripts 12–15 cover Phase 3.8 and 16–19 cover Phase 3.9.

See [order verification](../../docs/order_seed_verification.md),
[order item verification](../../docs/order_item_seed_verification.md),
[payment verification](../../docs/payment_seed_verification.md) and
[reconciliation and data quality](../../docs/reconciliation_and_data_quality.md).
