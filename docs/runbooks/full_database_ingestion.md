# Full database ingestion

Steps 4.1 and 4.2 move the six source tables to local raw storage. The extraction
opens the existing development ingestion profiles. It never seeds, updates or
deletes business records. Keep raw customer details on the local Linux filesystem.

## First run in WSL

Start from the repository root on Python 3.12 with the existing project dependencies
and the provisioned ingestion accounts. Check that Git ignores both data and reports.
The schema verifier uses the existing Phase 3 inspection connections.

```bash
docker compose up -d --wait
git check-ignore -v data/raw/crm/example/customers.jsonl data/raw/_runs/example/manifest.json
git check-ignore -v outputs/gx_validation/raw-example/index.html
.venv/bin/python scripts/verification/21_verify_source_schemas.py
.venv/bin/python -m pytest tests/test_full_ingestion.py -q
docker compose -f compose.test.yaml up -d --wait
.venv/bin/python -m pytest integration_tests/test_full_ingestion_databases.py -v
```

Check all commands before continuing. The integration tests use the isolated
Compose test fixtures. They insert a small example and may reset test data.
Keep the same terminal for the next commands.

```bash
RUN_ID="full-$(date -u +%Y%m%d-%H%M%S)"
echo "$RUN_ID"
PYTHONPATH=src .venv/bin/python -m ingestion.run_full --run-id "$RUN_ID" --page-size 10000
```

After a successful extraction, verify the stored files. In a new terminal set
RUN_ID to the exact printed ID. Repeating this verification opens no databases.

```bash
.venv/bin/python scripts/verification/24_verify_raw_snapshot.py --run-id "$RUN_ID"
cat "data/raw/_runs/$RUN_ID/manifest.json"
git status --short --untracked-files=all
git diff --check
```

Use a fresh ID for each intentional extraction. Omitting the ID during extraction
generates a UUID. A previously reserved ID will never overwrite data. A second
full run creates an independent snapshot. Read a single successful manifest at
a time. Combining files from all runs would double-count unchanged rows.

## How the six files get published

1. The CLI reserves a new run directory under data/raw/_runs with a RUNNING
   manifest. The run ID identifies one extraction attempt.
2. Each source gets one read-only repeatable-read transaction through
   source_accounts.source_session. The two CRM tables share one snapshot.
   The four e-commerce tables share another. The recorded UTC times bracket
   each transaction and are observational. They are neither incremental
   cursors nor proof of a single atomic cross-database snapshot.
3. SQL counts rows and distinct non-null primary keys. SQL also calculates
   ordered units and merchandise value for order items, plus attempted value
   and net paid for payments. An empty table fails this first full-load policy.
   No seed count is hardcoded. The v1 schema verifier checks full metadata.
   Extraction also checks live column names and serialized value types.
4. Each page is ordered by primary key. After the first page, SQL selects
   keys greater than the previous final ID. A 10,000-row page size controls
   memory. All pages for a table share one JSONL file. No progress watermark
   survives this full run. The separate GX chunks contain at most 50,000 rows.
5. The job flushes each page and reads it back, then compares every field by
   key through the existing normalization and comparison functions. It records
   an expected SHA-256 while writing. After both transactions close it reopens
   each file, checks its bytes and digest, recalculates totals and checks key
   order across page boundaries. The initial IDs have fixed-width numeric
   suffixes and uppercase ASCII prefixes. Review the order check before
   introducing keys whose database collation differs from Python ordering.
6. New full runs use manifest version 2. GX checks all six decoded tables.
   Script 24 still accepts version 1 with evidence for order items and
   payments. Existing files need no rewrite. GX reports go
   to outputs/gx_validation/raw-RUN_ID/. Each docs path in the manifest is
   relative to that directory. Chunk checks are complemented by a whole-file
   key check. GX report files can contain sample values. Keep them private.
7. Checked directories move to data/raw/crm/RUN_ID/ and
   data/raw/ecommerce/RUN_ID/. The manifest changes to PASS by an atomic
   file replacement only at the end. This is the publication signal. Separate
   directory moves do not form a cross-directory transaction. Consumers must
   reject missing, incomplete and failed manifests, even if files are visible.
8. Script 24 checks the saved manifest and six files offline. It does not
   query current source data or rerun GX. The digest detects accidental edits.
   Someone who can replace both files and manifest could change the evidence.

## File representation and business meaning

UTF-8 JSON Lines uses one object per row in a fixed column order. Embedded
newlines are escaped. Money is decimal text with two fractional digits.
Read it as Decimal or an exact Spark decimal. Quantities use JSON integers,
flags use booleans and leading zeroes in identifiers and postcodes are retained.
Timezone-aware database timestamps become UTC ISO 8601 values with microseconds.
The seeded MySQL customer DATETIME is assumed to be UTC, consistent with the
project convention. Revisit that decision for another source system.

For ORD000007 the failed attempt of RM 6.14 and paid attempt of RM 6.14
contribute RM 12.28 to attempted value and RM 6.14 to net paid. The net
calculation includes PAID only under the current full-refund model. The item
total includes every order status. Neither calculation uses the current product
catalog price.

## Failures and recovery

- Exit 0 means success. Exit 1 means a failed explicit check. Exit 2 covers
  execution or argument errors, including unavailable credentials, malformed
  inputs and reused IDs. Check the run ID, stage and error type. A failure
  before ID reservation may leave no new manifest.
- FAIL or ERROR directories retain partial evidence. A terminated process may
  leave RUNNING. A disk failure can also prevent the final status update.
  Never promote any of these runs manually. Investigate the stage first.
- For a transient connection failure, check Compose and access, then retry
  the entire extraction with a fresh ID. Each retry takes fresh snapshots.
  Resolve data or schema failures before trying again. Automatic retries and
  incremental recovery are outside this initial full snapshot implementation.
- Keep the last verified run intact. A successful offline verification shows
  consistency with the stored manifest at the time of verification. It cannot
  establish the present state of a changing source.
- The implementation targets a trusted local WSL filesystem with one writer
  per run and no external editing of run folders. Keep raw files, GX reports
  and credentials out of Git. Share only sanitized terminal summaries.

## Regression checks before a pull request

```bash
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m pytest integration_tests/ -q
.venv/bin/python -m pip check
git status --short --untracked-files=all
git diff --cached --check
```
