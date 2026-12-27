"""Local change index. The SQLite commit publishes both tables together."""

from contextlib import contextmanager
from datetime import UTC
from hashlib import sha256
import json
import sqlite3

from .records import CheckFailed, FIELDS, decode
from .snapshot import manifest_path, now, save, verify_run


TRACKED = ("orders", "payments")


def cursor(table, row):
    stamp = row["updated_at"]
    if stamp.utcoffset() is None:
        raise CheckFailed("Expected timezone-aware updated_at")
    return (stamp.astimezone(UTC).isoformat(timespec="microseconds"), row[FIELDS[table][0]])


def fingerprint(line):
    return sha256(line).digest()


def database(raw):
    return raw.parent / "checkpoints" / "ecommerce_v1.sqlite3"


@contextmanager
def transaction(raw, *, create=False):
    path = database(raw)
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.is_file():
        raise CheckFailed("Initialize the checkpoint from a verified full run first")
    db = sqlite3.connect(path, timeout=2, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()  # An uncommitted change rolls back, including during exceptions.


def latest(db):
    record = db.execute("SELECT report FROM commits ORDER BY sequence DESC LIMIT 1").fetchone()
    if not record:
        raise CheckFailed("Missing checkpoint history")
    return json.loads(record[0])


def publish(db, report):
    db.execute("INSERT INTO commits(run_id, report) VALUES (?, ?)",
               (report["run_id"], json.dumps(report, allow_nan=False)))


def initialize(raw, base_id):
    """A fresh checkpoint is seeded once, exclusively from verified landing files."""
    with transaction(raw, create=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS commits (
            sequence INTEGER PRIMARY KEY, run_id TEXT UNIQUE, report TEXT NOT NULL)""")
        if db.execute("SELECT 1 FROM commits LIMIT 1").fetchone():
            raise CheckFailed("Already initialized. Use status or run, never reset implicitly")
        base = verify_run(base_id, raw)
        db.execute("""CREATE TABLE versions (
            dataset TEXT NOT NULL, id TEXT NOT NULL, stamp TEXT NOT NULL, digest BLOB NOT NULL,
            PRIMARY KEY (dataset,id)) WITHOUT ROWID""")
        report = {"mode": "baseline", "base_run_id": base_id, "run_id": base_id,
                  "status": "PASS", "datasets": {}, "started_at": now()}
        for table in TRACKED:
            info = base["datasets"][table]
            count = 0
            high = None
            hasher = sha256()
            with (raw / info["file"]).open("rb") as stream:
                for line in stream:
                    row = decode(table, line)
                    pair = cursor(table, row)
                    high = pair if high is None else max(high, pair)
                    hasher.update(line)
                    db.execute("INSERT INTO versions VALUES (?,?,?,?)",
                               (table, pair[1], pair[0], fingerprint(line)))
                    count += 1
            if not high or hasher.hexdigest() != info["sha256"] or count != info["compared"]:
                raise CheckFailed("Baseline changed during initialization")
            report["datasets"][table] = {"after": list(high), "known_rows": count,
                                         "sha256": info["sha256"]}
        report["finished_at"] = now()
        publish(db, report)
    return report


def remember(db, table, row, line):
    """Return the observed change, rejecting a backwards revision of a known key."""
    stamp, key = cursor(table, row)
    digest = fingerprint(line)
    old = db.execute("SELECT stamp,digest FROM versions WHERE dataset=? AND id=?",
                     (table, key)).fetchone()
    if old:
        if old[0] > stamp:
            raise CheckFailed(f"updated_at regressed for an existing {table} key")
        if old[1] == digest:
            return "unchanged"
        db.execute("UPDATE versions SET stamp=?,digest=? WHERE dataset=? AND id=?",
                   (stamp, digest, table, key))
        return "updated"
    db.execute("INSERT INTO versions VALUES (?,?,?,?)", (table, key, stamp, digest))
    return "new"


def export_committed(raw, report):
    """Repair a missing JSON export after SQLite commit and before file publication."""
    path = manifest_path(raw, report["run_id"])
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing == report:
            return
        if existing.get("status") != "RUNNING" or existing.get("run_id") != report["run_id"]:
            raise CheckFailed("Manifest disagrees with committed checkpoint")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    save(path, report)
