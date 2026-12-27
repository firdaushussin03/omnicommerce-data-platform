"""Publish one six-table snapshot only after every required check succeeds."""

from datetime import UTC, datetime
import json
from pathlib import Path
import re
from time import perf_counter

from source_accounts import TABLES, source_session

from .extract import check_file, extract_table
from .quality import validate_raw
from .records import CheckFailed, FIELDS, check_contract, columns


ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
REPORTS = ROOT / "outputs" / "gx_validation"
QUALITY_TABLES = {"order_items", "payments"}
BOUNDARY = "source_to_raw"


def now():
    return datetime.now(UTC).isoformat()


def manifest_path(raw, run_id):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", run_id):
        raise ValueError("Use a lowercase run ID of 1 to 64 safe characters")
    return raw / "_runs" / run_id / "manifest.json"


def save(path, manifest):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temp.replace(path)


def check_metadata(table, info):
    count = info["source_controls"]["rows"]
    if info["columns"] != columns(table) or info["key"] != FIELDS[table][0]:
        raise CheckFailed("Unexpected file schema")
    if table in QUALITY_TABLES:
        checks = info["gx"]
        if (not checks or sum(x["rows"] for x in checks) != count
                or any(x["passed"] <= 0 or x["rows"] <= 0 for x in checks)):
            raise CheckFailed("Incomplete GX evidence")


def verify_run(run_id, raw=RAW):
    """Offline verification. Derive every file path from local constants and the ID."""
    path = manifest_path(raw, run_id)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (manifest.get("status") != "PASS" or manifest.get("run_id") != run_id
            or manifest.get("mode") != "full" or manifest.get("boundary") != BOUNDARY
            or manifest.get("version") != 1 or set(manifest["datasets"]) != set(FIELDS)
            or set(manifest["snapshots"]) != set(TABLES)):
        raise CheckFailed("Expected one completed full snapshot")
    total = 0
    for source, tables in TABLES.items():
        for table in tables:
            info = manifest["datasets"][table]
            relative = f"{source}/{run_id}/{table}.jsonl"
            if (info["file"] != relative or info["dataset"] != table
                    or info["source"] != source or info["status"] != "PASS"):
                raise CheckFailed("Unexpected dataset metadata")
            check_metadata(table, info)
            actual = check_file(raw / relative, table, info)
            if actual != info["raw_controls"]:
                raise CheckFailed("Incorrect recorded raw totals")
            total += actual["rows"]
    if manifest["total_rows"] != total:
        raise CheckFailed("Incorrect manifest total")
    return manifest


def run_full(run_id, page_size=10_000, *, raw=RAW, reports=REPORTS,
             session=source_session, quality=validate_raw):
    if type(page_size) is not int or not 1 <= page_size <= 50_000:
        raise ValueError("Page size must be between 1 and 50000")
    path = manifest_path(raw, run_id)
    # Directory creation reserves the ID across concurrent local writers.
    # A retry must never overwrite, resume or silently append to an older attempt.
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=False)
    start = perf_counter()
    manifest = {
        "version": 1, "run_id": run_id, "mode": "full", "boundary": BOUNDARY,
        "started_at": now(), "status": "RUNNING", "page_size": page_size,
        "snapshots": {}, "datasets": {}, "stage": "contract",
        "format": "UTF-8 JSON Lines", "quality_report_dir": f"raw-{run_id}",
    }
    save(path, manifest)
    staging = path.parent / "staging"
    try:
        check_contract(TABLES)
        for source, tables in TABLES.items():
            manifest["stage"] = f"open {source}"
            folder = staging / source / run_id
            folder.mkdir(mode=0o700, parents=True)
            with session(source, "ingest") as conn:
                snapshot = {
                    "started_at": now(), "isolation": "REPEATABLE READ",
                    "read_only": True, "purpose": "ingest",
                }
                manifest["snapshots"][source] = snapshot
                for table in tables:
                    manifest["stage"] = f"extract {table}"
                    save(path, manifest)
                    info = extract_table(conn, source, table, folder / f"{table}.jsonl", page_size)
                    manifest["datasets"][table] = info
                    print(f"Extracted {source}.{table} | {info['compared']:,} rows", flush=True)
                manifest["stage"] = f"close {source}"
            snapshot["finished_at"] = now()

        # Release both DB transactions before running GX or publishing any files.
        for table, info in manifest["datasets"].items():
            manifest["stage"] = f"verify {table}"
            save(path, manifest)
            candidate = staging / info["file"]
            info["raw_controls"] = check_file(candidate, table, info)
            if table in QUALITY_TABLES:
                manifest["stage"] = f"quality {table}"
                info["gx"] = quality(candidate, table, reports / manifest["quality_report_dir"])
            check_metadata(table, info)
            info["status"] = "PASS"
            print(f"PASS {table} | {info['raw_controls']}", flush=True)

        manifest["stage"] = "publish"
        for source in TABLES:
            target = raw / source / run_id
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() or target.is_symlink():
                raise FileExistsError("Raw folder already exists")
        for source in TABLES:
            (staging / source / run_id).rename(raw / source / run_id)
        manifest["total_rows"] = sum(v["compared"] for v in manifest["datasets"].values())
        manifest.update(status="PASS", stage="complete", finished_at=now(),
                        duration_seconds=round(perf_counter() - start, 4))
        # This single atomic file replacement is the publication point.
        save(path, manifest)
        return manifest
    except Exception as exc:
        manifest.update(status="FAIL" if isinstance(exc, CheckFailed) else "ERROR",
                        error_type=type(exc).__name__, finished_at=now(),
                        duration_seconds=round(perf_counter() - start, 4))
        save(path, manifest)
        raise
