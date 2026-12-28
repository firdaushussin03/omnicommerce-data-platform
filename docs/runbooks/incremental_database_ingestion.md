# Step 4.3 — Incremental orders and payments

## Purpose and boundaries

Use the successful full run as the initial state. For each subsequent PostgreSQL
snapshot, land one complete current row for each new or changed ID observed in
the extraction window. An identical repeat emits no changes. Keep the full
snapshot and every committed delta. A downstream consumer should start with the
baseline and upsert by primary key in commit order. Only accept committed runs
with matching PASS manifests and validated artifacts. Never glob all JSONL files.

The Phase 4.2 full extractor stays available for all six tables. Customer creation
time cannot capture edits. Addresses and items lack update timestamps. Products
have an updated_at column but maintenance has yet to be verified. Use snapshots
for these four tables. Orders and payments also require writers to maintain
updated_at reliably. These two are the project's first timestamp extraction trial.

## Run in WSL from the repository root

Copy the package into the project after installing the full ingestion files.
It adds only new files. Keep data/checkpoints/.gitignore in the repository.

```bash
git check-ignore -v data/checkpoints/ecommerce_v1.sqlite3 data/raw/_runs/example/manifest.json
docker compose -f compose.test.yaml up -d --wait
.venv/bin/python -m pytest tests/test_incremental_ingestion.py -q
.venv/bin/python -m pytest integration_tests/test_incremental_postgres.py -v -s
```

The integration fixture uses the isolated test databases and can reset their
data. Its first case creates timestamp ties, a late order, a paid update and a
replay. Its second case deliberately misses an old payment with a short lookback,
checks that both tables rolled back, then recovers it with a wider window.
No change simulation runs against the development services.

Initialize once using your verified baseline ID. The ID below is the original
development full run. Substitute the actual verified run ID in another checkout.

```bash
PYTHONPATH=src .venv/bin/python -m ingestion.run_incremental init --base-run-id full-20261223-012234
PYTHONPATH=src .venv/bin/python -m ingestion.run_incremental status
```

Initialization re-verifies all six files offline before indexing the two tracked
tables. It records the maximum (updated_at, primary key) present in each file,
even when the last ID differs from the row with the latest timestamp. It refuses
to reset an existing baseline. Reopening the shell does not require another init.

```bash
docker compose up -d --wait
INC_ID="inc-$(date -u +%Y%m%d-%H%M%S-%N)"
PYTHONPATH=src .venv/bin/python -m ingestion.run_incremental run \
  --run-id "$INC_ID" --page-size 10000 --lookback-hours 24
cat "data/raw/_runs/$INC_ID/manifest.json"
wc -l "data/raw/ecommerce/$INC_ID/"*.jsonl
```

Perform a second extraction with a fresh automatic ID and audit the chain.

```bash
PYTHONPATH=src .venv/bin/python -m ingestion.run_incremental run
.venv/bin/python scripts/verification/25_verify_incremental_history.py
git status --short --untracked-files=all
```

## How to read the output

- known is the current number of keys in the checkpoint for the table.
- read is the candidate count from the timestamp window, including repeated keys.
- new counts keys absent from the local index. updated counts keys whose canonical
  row changed, including a timestamp-only edit. unchanged counts identical rows.
- written equals new plus updated. read equals written plus unchanged.
- The two payment totals in source_controls describe the whole candidate window.
  Totals in delta_controls describe only emitted versions. Neither is a revenue
  change. A move from PAID to REFUNDED requires replacing the old state or
  subtracting its contribution when computing the net change.
- On an unchanged seed, read can be positive while written is zero. The extractor
  still creates two empty files with verified zero counts and checksums.
  New reports use version 2. GX runs on each nonempty orders or payments
  delta. An empty delta has an empty gx list. Version 1 history still verifies
  with the original payment checks. Keep the same checkpoint database.
  Orders use contract, cursor, key, field and population checks.
- The page limit controls rows per query. The lookback controls the time range.
  A 24-hour lookback is a starting choice for the exercise. Measure real delays
  to select an operational value.

## Query and reconciliation

Use one read-only repeatable-read transaction through oc_ecommerce_ingest for
both datasets. For each table the previous committed maximum timestamp minus
the lookback gives an inclusive lower bound. A descending source query determines
the inclusive upper pair in this snapshot. Re-read the full timestamp boundary
even at zero hours. This covers a late row with a lower ID at the same instant.

For example, if the previous pair is (10:00, ORD000007), a row arriving at
(10:00, ORD000006) can still qualify in the next run. Within a single run the
next page starts strictly after the last pair read. This prevents skipping tied
timestamps and prevents reading the same page repeatedly. IDs here are the
project's fixed-width uppercase ASCII identifiers.

SQL checks the count and distinct keys over the same window. Payments also use
exact attempted and paid sums. An additional source-wide count helps flag
population drift. This adds database work even when very few rows are returned.
Payment window queries may scan and sort because the current indexes do not
include (updated_at, payment_id). Benchmark before adding an index.

Each observed row uses Phase 4.2 canonical encoding and a local SHA-256
fingerprint comparison. Changed rows are decoded and compared by key and field
with the existing Pandas reconciliation code. Closed files are verified again.
Files are sorted by update time and ID. Script 24 is for full files only.
Script 25 checks the baseline, replays the committed deltas into a temporary
index and compares it with the local versions and watermarks. It can take
longer than a small incremental run. It opens no source connection.

## Failure handling

The local Python sqlite3 database at data/checkpoints/ecommerce_v1.sqlite3
stores run records, per-key fingerprints, timestamps and both watermarks.
It is local WSL state. No new external service or pip dependency is required.
One writer uses a SQLite transaction. Both tables advance together after
reconciliation and validation. Prefer one process at a time, including audits.

- Exit 0 indicates success. Exit 1 indicates a rejected check. Exit 2 indicates
  a runtime, setup or argument problem. A duplicate ID cannot overwrite files.
- Before a commit, any failure rolls back both tables. A failed run can leave
  partial files. A killed process can leave a RUNNING manifest. Keep evidence
  and do not manually mark a run successful.
- SQLite is authoritative. After a commit the PASS JSON report is exported.
  If export is interrupted, use status and script 25 first. The verifier can
  restore a missing or RUNNING JSON export from the committed record. A conflict
  with a different saved report fails the check.
- Retry a transient failure with a fresh run ID after checking status and the
  manifest. For a confirmed late insert, retry with a sufficiently wide
  --lookback-hours value. No automatic retries are performed.
- A falling maximum, an observed backwards timestamp or a population mismatch
  blocks publication. Investigate and reconcile the full source before rebasing.
  Retain the checkpoint and all input artifacts. Never delete local state just
  to bypass a failure. An offline audit verifies saved history, not source currency.

## What timestamp polling can miss

An update with a stale timestamp outside the lookback can silently escape this
scan. Changing several times between reads produces only the visible final
version. A count guard can flag many deletions, but it cannot identify all
deletions or offsetting changes. Large future timestamps can push the next
window too far forward. Keep periodic full comparisons and plan explicit
handling of late data and deletes. Log-based CDC remains a separate phase.
