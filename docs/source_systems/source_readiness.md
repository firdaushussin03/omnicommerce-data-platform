# Source database readiness for batch ingestion

Scope is the six initial development tables on MySQL 8.4 and PostgreSQL 17.
Run from the WSL project root. Work on an existing seeded volume. Do not
reseed to make a check pass. Review a failed check first.

## Access migration 001

| Login | Scope | New direct table grants |
|---|---|---|
| oc_crm_app | customers, customer_addresses | SELECT, INSERT |
| oc_crm_ingest | customers, customer_addresses | SELECT |
| oc_ecommerce_app | products, orders, order_items, payments | SELECT, INSERT |
| oc_ecommerce_ingest | products, orders, order_items, payments | SELECT |

The application profiles support inserts into these tables with explicit IDs.
Updates and deletes need a separate reviewed use case. Batch extraction uses
the ingestion profiles. Existing seeding, schema inspection and historical
verification keep their original identity checks. The PostgreSQL owner is
still privileged. These new profiles do not replace the administration of
the source systems. Neither reader is a replication login.

The runner connects to the local development Compose services only. It
expects the original container root password variable in the MySQL service
and the existing .env e-commerce administrator settings. It uses the local
MySQL socket inside the container. The '%' host match accommodates the
Docker bridge. Keep the two host ports bound to 127.0.0.1 and the Docker
network private. Review network boundaries again before any wider deployment.

Run the preview first.

```bash
docker compose up -d --wait
.venv/bin/python scripts/verification/21_verify_source_schemas.py
.venv/bin/python scripts/admin/001_source_accounts.py
```

Review the target names and table grants. The following command creates
missing accounts, applies the reviewed grants and sets a read-only
transaction default for the PostgreSQL ingestion login. It leaves business
tables, current passwords, ownership, WAL settings and existing .env intact.

```bash
.venv/bin/python scripts/admin/001_source_accounts.py --apply
.venv/bin/python scripts/verification/22_verify_source_access.py
```

On WSL, each login has its own generated password in a private JSON file
under ~/.config/omnicommerce/development-v1/ (directory 0700, files 0600).
Keep them outside Git. Do not post these files or administrator output.
Local processes under the same OS account can still read the credentials.
Use a secret manager and separate runtime identities for a shared deployment.

Rerunning with matching credentials rechecks existing accounts and reapplies
the grants. No existing password is rotated. If a name is taken and the
matching credentials are unavailable, stop and review with the database
owner. Never delete a volume or reset a role to bypass this guard.
PostgreSQL commits its grants in one transaction. MySQL account statements
can commit separately. If interrupted, retain the private files, preview
again, then reapply. Extra privileges require investigation. The script
does not silently revoke grants. If rolling back, first stop users of the
new profiles, check ownership and dependencies, then revoke the exact grants
and remove only the new logins through a reviewed administrative change.

Verification checks live identities and table capabilities for the four
logins, with counts for the seed snapshot. It uses metadata instead of
submitting writes. The PostgreSQL checks include role flags, memberships
and CREATE on the database and public schema. MySQL checks the SHOW GRANTS
output of each account. This is scoped evidence. It does not certify every
server privilege, PUBLIC access, stored routine or future table.

## Phase 4 connection interface

```python
from source_accounts import source_session

with source_session("ecommerce") as connection:
    rows = connection.exec_driver_sql("SELECT COUNT(*) FROM public.orders").scalar_one()
    print(rows)
```

Pass "crm" for customer tables. The default uses a repeatable-read, read-only
transaction. Keep related controls and extraction in the same session per
source. The two engines have independent snapshots. The helper refuses to
fall back to an administrator password.

## Initialization and migration order

For an existing development volume, verify its deployed schema first.
The source tables are defined in MySQL 01–02 and PostgreSQL 01, 03–05.
PostgreSQL 02 is a product test. PostgreSQL 06–08 supply later indexes and
order-product uniqueness. PostgreSQL 09 enables monitoring after preloading.
Migration 001 in sql/migrations is a separate access change after the
tables exist. Apply it through the admin runner. Never wildcard-execute the
SQL tree. Test Compose has separate credentials and isolated fixtures.
The access migration intentionally targets development only. Verification
of existing schemas cannot establish clean-volume bootstrap reproducibility.

## Extraction choices and limits

| Source | Initial approach | Follow-up |
|---|---|---|
| customers | Full snapshot | created_at cannot identify edits |
| customer_addresses | Full snapshot | No change timestamp |
| products | Full snapshot | Confirm updated_at maintenance before incremental use |
| orders | Full snapshot | Candidate cursor (updated_at, order_id) |
| order_items | Full snapshot | No independent update timestamp |
| payments | Full snapshot | Candidate cursor (updated_at, payment_id) |

The December 22 inspection counted 2 additional registration rows, 209
additional order rows and 231 additional payment rows at shared timestamps.
Keyset pagination needs a tie-breaker. Test a boundary with two IDs at the
same time. A timestamp default alone does not maintain later updates.
Before relying on a watermark, test update behavior, late commits, replay,
deletions and checkpoint recovery. Advance only after landing and successful
reconciliation. Phase 4 controls must come from the actual extraction
window. The seed counts in script 22 apply only to this readiness check.

The observed PostgreSQL wal_level was replica. Keep it unchanged in this
migration. Logical decoding, publications, slots and a dedicated CDC
identity belong to the later streaming implementation. File and API
ingestion remains in Phase 4 alongside the databases.

## Regression checkpoint

```bash
bash scripts/verification/23_check_source_readiness.sh
```

This runs the schema and access checks, CRM/product/order reconciliation,
shared order-item and payment reconciliation, stored GX checks, both pytest
suites and Git whitespace checks. Tests use the isolated test services and
may reset test fixtures. Only run against your normal local test settings.
Review reports under outputs locally. Recheck git diff --cached --check
after staging because Git skips untracked files. Record actual results in
the pull request, including any manual fixes or unresolved limitations.
