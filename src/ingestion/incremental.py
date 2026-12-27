"""One read-only PostgreSQL snapshot, two coordinated incremental datasets."""

import json
from time import perf_counter

from source_accounts import source_session

from .checkpoints import (TRACKED, cursor, export_committed, fingerprint, latest,
                          publish, transaction)
from .quality import validate_raw
from .records import CheckFailed, decode
from .snapshot import RAW, REPORTS, manifest_path, now, save, verify_run
from .windows import check_delta, extract_window


def check_quality(info):
    rows = info["compared"]
    reports = info["gx"]
    if (sum(r["rows"] for r in reports) != rows
            or any(r["passed"] != 15 or r["rows"] <= 0 for r in reports)):
        raise CheckFailed("Missing or incomplete payment quality evidence")


def verify_delta(raw, report):
    if report["status"] != "PASS" or set(report["datasets"]) != set(TRACKED):
        raise CheckFailed("Incomplete incremental run")
    for table in TRACKED:
        info = report["datasets"][table]
        check_delta(raw, report["run_id"], table, info)
        if table == "payments":
            check_quality(info)


def replay_files(db, raw, entry, expected):
    """Rebuild latest key fingerprints on disk without loading all rows into Pandas."""
    for table in TRACKED:
        info = entry["datasets"][table]
        with (raw / info["file"]).open("rb") as stream:
            for line in stream:
                stamp, key = cursor(table, decode(table, line))
                db.execute("INSERT OR REPLACE INTO replay VALUES (?,?,?,?)",
                           (table, key, stamp, fingerprint(line)))
        high = db.execute(
            "SELECT stamp,id FROM replay WHERE dataset=? ORDER BY stamp DESC,id DESC LIMIT 1",
            (table,),
        ).fetchone()
        if high != tuple(expected["datasets"][table]["after"]):
            raise CheckFailed("Replayed cursor differs from checkpoint")


def verify_history(raw=RAW):
    """Offline audit of the baseline and all committed delta artifacts."""
    with transaction(raw) as db:
        head = latest(db)
        base = verify_run(head["base_run_id"], raw)
        db.execute("""CREATE TEMP TABLE replay (
            dataset TEXT, id TEXT, stamp TEXT, digest BLOB,
            PRIMARY KEY(dataset,id)) WITHOUT ROWID""")
        previous = None
        for (payload,) in db.execute("SELECT report FROM commits ORDER BY sequence"):
            entry = json.loads(payload)
            if entry["base_run_id"] != base["run_id"]:
                raise CheckFailed("Unexpected baseline")
            if previous is None:
                if entry["mode"] != "baseline" or entry["run_id"] != base["run_id"]:
                    raise CheckFailed("Invalid first checkpoint")
                for table in TRACKED:
                    if entry["datasets"][table]["sha256"] != base["datasets"][table]["sha256"]:
                        raise CheckFailed("Baseline fingerprint changed")
            else:
                if entry["parent_run_id"] != previous["run_id"]:
                    raise CheckFailed("Parent mismatch")
                for table in TRACKED:
                    if entry["datasets"][table]["before"] != previous["datasets"][table]["after"]:
                        raise CheckFailed("Cursor discontinuity")
                verify_delta(raw, entry)
                export_committed(raw, entry)
            replay_files(db, raw, base if previous is None else entry, entry)
            previous = entry
        for table in TRACKED:
            count = db.execute("SELECT COUNT(*) FROM versions WHERE dataset=?", (table,)).fetchone()[0]
            if count != head["datasets"][table]["known_rows"]:
                raise CheckFailed("Checkpoint count drift")
        if (db.execute("SELECT * FROM replay EXCEPT SELECT * FROM versions LIMIT 1").fetchone()
                or db.execute("SELECT * FROM versions EXCEPT SELECT * FROM replay LIMIT 1").fetchone()):
            raise CheckFailed("Replayed versions differ from checkpoint")
    return head


def run_incremental(run_id, page_size=10_000, lookback_hours=24, *,
                    raw=RAW, reports=REPORTS, session=source_session, quality=validate_raw):
    if type(page_size) is not int or not 1 <= page_size <= 50_000:
        raise ValueError("Invalid page size")
    if type(lookback_hours) is not int or not 0 <= lookback_hours <= 8760:
        raise ValueError("Invalid lookback")
    path = manifest_path(raw, run_id)
    start = perf_counter()
    with transaction(raw) as db:
        parent = latest(db)
        if parent["mode"] == "incremental":
            verify_delta(raw, parent)
            export_committed(raw, parent)
        if db.execute("SELECT 1 FROM commits WHERE run_id=?", (run_id,)).fetchone():
            raise FileExistsError("Committed ID")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=False)
        report = {
            "version": 1, "run_id": run_id, "base_run_id": parent["base_run_id"],
            "parent_run_id": parent["run_id"], "mode": "incremental",
            "boundary": "source_to_raw", "source": "ecommerce",
            "status": "RUNNING", "stage": "open", "started_at": now(),
            "page_size": page_size, "lookback_hours": lookback_hours,
            "datasets": {}, "quality_report_dir": f"raw-{run_id}",
        }
        save(path, report)
        try:
            folder = raw / "ecommerce" / run_id
            folder.mkdir(mode=0o700, parents=True, exist_ok=False)
            with session("ecommerce", "ingest") as conn:
                report["snapshot_started_at"] = now()
                for table in TRACKED:
                    report["stage"] = f"extract {table}"
                    save(path, report)
                    report["datasets"][table] = extract_window(
                        conn, db, table, parent["datasets"][table],
                        folder / f"{table}.jsonl", page_size, lookback_hours,
                    )
            report["snapshot_finished_at"] = now()
            report["stage"] = "quality"
            save(path, report)
            payments = report["datasets"]["payments"]
            payments["gx"] = quality(
                raw / payments["file"], "payments", reports / report["quality_report_dir"]
            ) if payments["compared"] else []
            check_quality(payments)
            report["stage"] = "verification"
            for table in TRACKED:
                check_delta(raw, run_id, table, report["datasets"][table])
            report.update(status="PASS", stage="complete", finished_at=now(),
                          duration_seconds=round(perf_counter() - start, 4))
            publish(db, report)
        except Exception as exc:
            report.update(status="FAIL" if isinstance(exc, CheckFailed) else "ERROR",
                          error_type=type(exc).__name__, finished_at=now(),
                          duration_seconds=round(perf_counter() - start, 4))
            save(path, report)
            raise
    # Only expose PASS after the SQLite commit. A crash here is repaired by verify.
    export_committed(raw, report)
    return report
