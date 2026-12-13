# OmniCommerce — Historical verification scripts

Study reference for the Phase 3 initial source snapshot, through Step 3.7.10A. Copy the `scripts/verification/` folder into the repository root (alongside `src/`, `tests/` and `sql/`). Run from the root with `.venv/bin/python scripts/verification/10_reconcile_orders.py`, for example. No virtual environment activation needed. Start the development containers with `docker compose up -d --wait` for database-dependent scripts. Existing `.env`, dependencies, and project modules are required; no credentials are included. Do not run with Python `-O` because some historical checks use `assert`.

These are **adaptations**, not an exact archive of every historic chat command. Scripts 07–10 and 11 are based on complete code supplied in this conversation; 01–06 reconstruct earlier checks from the handover, available command fragments, known signatures and observed outcomes. The original earlier transcript bodies are incomplete; in particular the earlier connection, product and address smoke checks cannot be guaranteed verbatim. Script 04 combines the historical address reconciliation with an additional customer reconciliation for convenience. The helper `_common.py` is new: it resolves the project path, verifies the intended development target, opens read-only transactions for retrieval, and disposes engines. The scripts are not part of the application pipeline, pytest suites or Airflow DAGs. No scripts write orders or other business records. Existing permanent SQL files and normal seed/backfill CLI commands are not duplicated here.

| File | Origin | Purpose |
|---|---|---|
| 01_verify_database_connections.py | Reconstructed | Verify MySQL and PostgreSQL identity/version |
| 02_profile_customers.py | Reconstructed from Step 3.7.2B paste | Registration timestamps, monthly distribution, prefix stability |
| 03_profile_customer_addresses.py | Reconstructed | Generate 12,000 addresses, validate, profile distribution |
| 04_reconcile_crm.py | Reconstructed + combined | Compare stored CRM customers and addresses with generator |
| 05_profile_products.py | Reconstructed | Generate and validate 1,000 products, prices, category prefixes |
| 06_reconcile_products.py | Reconstructed from Phase 3.6 handover | Compare all seven stored product fields |
| 07_verify_customer_extraction.py | Adapted from 3.7.3 | Extract actual 10,000 CRM references and verify UTC |
| 08_profile_orders.py | Adapted from 3.7.4 | Generate 100,000 orders, profile status/month/segments |
| 09_verify_order_generation_validation.py | Adapted from 3.7.5 | Time extraction, generation and independent validation |
| 10_reconcile_orders.py | Adapted from 3.7.10A | Full-field order comparison, referential integrity and chronology |
| 11_demo_order_batching.py | Adapted from Code Q&A | Demonstrate list slicing and batching |
| _common.py | New shared helper | Guard database connections, read rows, compare datasets |

## Expected historical snapshot

10,000 customers; 12,000 addresses; 1,000 products (950 active/50 inactive); 100,000 orders; 7,998 purchasing customers. For scripts 04, 06 and 10, missing/unexpected/mismatched IDs should be zero when the original deterministic dataset is unchanged. Order reconciliation additionally expects zero orphans and zero orders before registration. A prior local run of the original 3.7.10A command took 2.6000 seconds; duration is not a correctness requirement.

These are snapshot-specific checks. Future CDC updates, added records, changed generators, altered reference data or seed changes can legitimately cause a failure. Do not delete or overwrite data just to make these checks pass. The two databases are not read under a distributed atomic snapshot: avoid concurrent writes while reconciling. The historical scripts materialize complete datasets in memory; they are not designed for unbounded production workloads. The scripts were syntax-checked when packaged, not executed against your database. Earlier reconstructed APIs should be checked against the current source if they have changed.
