# Step 4.4 — Supplier inventory ingestion

## Why supplier files need a different checkpoint

A supplier reports stock on a date. The warehouse has 120 units on Monday and
118 on Tuesday. Adding both snapshots would suggest 238 units. Tuesday's
position is 118. A corrected Tuesday file with 125 replaces the earlier 118 in
the current view. The original stays available for audit.

A date watermark alone would skip a Monday delivery arriving on Wednesday.
The registry here is the ordered set of successful inventory manifests for one
full snapshot. Each delivery key is (supplier, snapshot date, version).
The latest accepted version of each supplier-day contributes to the current
history. Only the latest day's quantities contribute to latest_day_units.

## Run from WSL

Use Python 3.12 and the existing virtual environment. Add one line
`openpyxl==3.1.5` to requirements.txt. Use a completed full snapshot that
includes products. These commands use the existing development baseline.

```bash
cd ~/projects/omnicommerce-data-platform
.venv/bin/python -m pip install "openpyxl==3.1.5"
.venv/bin/python -m pip check
.venv/bin/python -m pytest tests/test_supplier_inventory.py -q
.venv/bin/python -m pytest integration_tests/test_inventory_files.py -v
BASE=full-20261223-012234
git check-ignore -v "data/generated/inventory/$BASE/deliveries.json" \
  "data/raw/inventory/$BASE/example/sample.csv" \
  data/raw/_runs/example/manifest.json outputs/gx_validation/example/index.html
```

Confirm all four generated paths are ignored. If a command fails, investigate
before continuing. There is no interaction with source databases or SQLite.
The two integration tests exercise real GX with temporary CSV and Excel inputs.

```bash
inventory=(env PYTHONPATH=src .venv/bin/python -m ingestion.run_inventory --base-run-id "$BASE")
"${inventory[@]}" generate
cat "data/generated/inventory/$BASE/deliveries.json"
head -n 4 "data/generated/inventory/$BASE/initial/SUP001_2026-11-28_v1.csv"
"${inventory[@]}" ingest initial
"${inventory[@]}" ingest initial
"${inventory[@]}" ingest late
.venv/bin/python scripts/verification/26_verify_inventory.py --base-run-id "$BASE"
"${inventory[@]}" ingest correction
.venv/bin/python scripts/verification/26_verify_inventory.py --base-run-id "$BASE"
.venv/bin/python scripts/verification/25_verify_incremental_history.py
git status --short --untracked-files=all
git diff --check
```

The Bash array holds the common command for this terminal session. Each ingest
reserves a fresh run ID. Use `--run-id inv-sample` after the batch name to
choose one explicitly. Read the printed manifest path to inspect the counts,
checksums, classification, and GX evidence. Resolve the GX docs path relative
to `outputs/gx_validation/inventory-RUN_ID/`.

## Exercise contract

- This is a local exercise with trusted simulated supplier workbooks.
- Start with a completed full manifest and recheck its product artifact for
  exact row and key counts, byte length, ordering and SHA-256. The product
  list comes from that frozen catalog. Active product IDs alternate in sorted
  order between SUP001 / WH001 (CSV) and SUP002 / WH002 (XLSX). Both are
  simulation choices. No product can appear before its creation day.
- Defaults are seed 42 and three days from 2026-11-28. Before first generation
  use `generate --seed 42 --days 7 --start 2026-11-24` for a week instead.
  Supported range is 3–31 days. File names come from deliveries.json. The
  penultimate day is held back and the final SUP001 file gets a second version.
  Quantities are deterministic. Workbook container metadata can vary.
- Each file is a complete replacement for that supplier on one date. Headers
  in order are supplier_id, product_id, warehouse_id, stock_quantity and
  snapshot_date. The row key contains every field except stock_quantity.
  Zero stock is valid. Missing quantities, negatives, fractions, formulas,
  wrong dates, repeated keys and incomplete product coverage fail the run.
  Excel must have one sheet called Inventory. Keep the input folders closed
  to editing while reading. Limits are 64 deliveries per batch and 8 MiB per file.
- The file list catches an entirely missing delivery. The normalized content
  digest uses sorted, typed rows, so reordering rows leaves the same logical
  file. A matching replay writes zero records. A changed payload using the
  same version fails. Versions must start at 1 and increase without gaps.
- Originals and normalized JSON Lines land under
  `data/raw/inventory/BASE/RUN_ID/`. A duplicate logs its incoming digest and
  reuses the accepted version. The Pandas comparison checks every key and
  stock quantity against the reopened JSONL and verifies row and unit totals.
  Nine GX expectations run on newly written rows. Duplicates alone skip GX.
- Only a PASS manifest in `data/raw/_runs/RUN_ID/manifest.json` publishes a
  run. An exclusive local Linux file lock serializes inventory writers.
  Failed or interrupted attempts can leave partial files. Never glob all raw
  files to compute stock. Read the successful manifests in sequence.
- Verification rereads accepted originals, checks hashes and normalized
  content, reconciles fields and totals, checks recorded GX counts and
  reconstructs version history. It does not rerun GX, authenticate the supplier
  or establish that a real warehouse holds the reported quantities.

## Expected first exercise with 950 eligible products

| Operation | Newly accepted files | Rows written | Current rows |
|---|---:|---:|---:|
| Initial, Nov 28 and 30 | 4 | 1,900 | 1,900 |
| Initial again | 0 | 0 | 1,900 |
| Late, Nov 29 | 2 | 950 | 2,850 |
| Correction, Nov 30 | 1 | 475 | 2,850 |

The first product in the corrected file increases by seven units. Compare
latest_day_units immediately before and after the correction. The date remains
Nov 30. Expect four successful runs, seven accepted versions, six supplier-days
and 2,850 current rows across the three dates. Historical files contain 3,325
rows including the superseded version. current_units_across_days is an audit
total across dates. Use latest_day_units for the latest stock position.
Additional successful replays increase the run count only.

## Recovery

Exit 0 means success. Exit 1 signals a failed data check. Exit 2 indicates a
runtime, argument or setup issue. Inspect the stage, error type and file named
in the output or manifest. Restore any missing original from a trusted copy.
Correct rejected inputs and retry the affected batch with a fresh run ID.
An accepted version is immutable. Corrections use the next version.
Generation refuses to overwrite an existing inbox. Reuse it on a retry.
Keep the baseline, manifest history and accepted raw files together.
This is a bounded local replay design. It scans previous accepted files during
each run. Large distributed datasets will need a different registry strategy.
