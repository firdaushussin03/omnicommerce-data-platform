"""PostgreSQL keyset extraction within a bounded repeatable-read window."""

from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256

from .checkpoints import TRACKED, cursor, remember
from .extract import reconcile_page
from .records import CheckFailed, FIELDS, decode, encode, money, prepare


def window(conn, table, previous, hours):
    if table not in TRACKED:
        raise ValueError("Unsupported incremental table")
    key = FIELDS[table][0]
    name = f"public.{table}"
    high = conn.exec_driver_sql(
        f"SELECT updated_at, {key} FROM {name} ORDER BY updated_at DESC, {key} DESC LIMIT 1"
    ).first()
    before = tuple(previous["after"])
    if not high:
        raise CheckFailed(f"Empty {table} source")
    after = cursor(table, {"updated_at": high[0], key: high[1]})
    if after < before:
        raise CheckFailed(f"Source maximum regressed for {table}")
    since = datetime.fromisoformat(before[0]) - timedelta(hours=hours)
    where = f"updated_at >= %s AND (updated_at, {key}) <= (%s, %s)"
    params = (since, high[0], high[1])
    extra = ""
    if table == "payments":
        extra = (", SUM(amount), "
                 "SUM(CASE WHEN payment_status='PAID' THEN amount ELSE 0 END)")
    row = conn.exec_driver_sql(
        f"SELECT COUNT(*), COUNT(DISTINCT {key}){extra} FROM {name} WHERE {where}", params
    ).one()
    if not row[0] or row[0] != row[1]:
        raise CheckFailed("Invalid source window")
    controls = {"rows": row[0], "unique_keys": row[1]}
    if table == "payments":
        controls.update(attempted_rm=money(row[2]), net_paid_rm=money(row[3]))
    count = conn.exec_driver_sql(f"SELECT COUNT(*) FROM {name}").scalar_one()
    info = {"before": list(before), "since_inclusive": since.isoformat(timespec="microseconds"),
            "after": list(after), "source_controls": controls, "known_rows": count}
    return info, where, params


def read_pages(conn, table, where, params, size):
    key = FIELDS[table][0]
    last = None
    while True:
        more = "" if last is None else f" AND (updated_at, {key}) > (%s, %s)"
        values = params + (() if last is None else last) + (size,)
        result = conn.exec_driver_sql(
            f"SELECT * FROM public.{table} WHERE {where}{more} "
            f"ORDER BY updated_at, {key} LIMIT %s", values
        )
        if set(result.keys()) != set(FIELDS[table]):
            raise CheckFailed("Unexpected source columns")
        rows = [prepare(table, item) for item in result.mappings()]
        if not rows:
            break
        yield rows
        last = (rows[-1]["updated_at"], rows[-1][key])
        if len(rows) < size:
            break


class Totals:
    def __init__(self):
        self.rows = 0
        self.attempted = self.paid = Decimal("0.00")

    def add(self, table, row):
        self.rows += 1
        if table == "payments":
            self.attempted += row["amount"]
            if row["payment_status"] == "PAID":
                self.paid += row["amount"]

    def result(self, table):
        values = {"rows": self.rows}
        if table == "payments":
            values.update(attempted_rm=money(self.attempted), net_paid_rm=money(self.paid))
        return values


def extract_window(conn, db, table, previous, path, size, hours):
    info, where, params = window(conn, table, previous, hours)
    counts = {"new": 0, "updated": 0, "unchanged": 0}
    scanned, emitted = Totals(), Totals()
    digest = sha256()
    last = None
    pages = compared = 0
    with path.open("x+b") as stream:
        for rows in read_pages(conn, table, where, params, size):
            pages += 1
            offset = stream.tell()
            changed = []
            for row in rows:
                pair = cursor(table, row)
                if (last is not None and pair <= last) or not (
                    info["since_inclusive"] <= pair[0] and pair <= tuple(info["after"])
                ):
                    raise CheckFailed("Invalid cursor order or window")
                last = pair
                line = encode(table, row)
                scanned.add(table, row)
                kind = remember(db, table, row, line)
                counts[kind] += 1
                if kind != "unchanged":
                    changed.append(row)
                    emitted.add(table, row)
                    digest.update(line)
                    stream.write(line)
            if changed:
                stream.flush()
                stream.seek(offset)
                actual = [decode(table, stream.readline()) for _ in changed]
                compared += reconcile_page(table, changed, actual)
    expected = info["source_controls"]
    if (last != tuple(info["after"]) or compared != emitted.rows
            or dict(scanned.result(table), unique_keys=scanned.rows) != expected):
        raise CheckFailed(f"Window reconciliation failed for {table}")
    known = db.execute("SELECT COUNT(*) FROM versions WHERE dataset=?", (table,)).fetchone()[0]
    if (known != previous["known_rows"] + counts["new"] or known != info["known_rows"]):
        raise CheckFailed(f"Population drift in {table}. Check deletes or late inserts")
    info.update(counts, pages=pages, compared=compared, delta_controls=emitted.result(table),
                bytes=path.stat().st_size, sha256=digest.hexdigest(),
                file=f"ecommerce/{path.parent.name}/{path.name}")
    return info


def check_delta(raw, run_id, table, info):
    relative = f"ecommerce/{run_id}/{table}.jsonl"
    if info["file"] != relative:
        raise CheckFailed("Unexpected delta path")
    path = raw / relative
    digest = sha256()
    totals = Totals()
    last = None
    with path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            row = decode(table, line)
            pair = cursor(table, row)
            if (last is not None and pair <= last) or not (
                info["since_inclusive"] <= pair[0] and pair <= tuple(info["after"])
            ):
                raise CheckFailed("Invalid delta order or window")
            last = pair
            totals.add(table, row)
    if (digest.hexdigest() != info["sha256"] or path.stat().st_size != info["bytes"]
            or totals.result(table) != info["delta_controls"]
            or totals.rows != info["new"] + info["updated"]
            or totals.rows != info["compared"]
            or totals.rows + info["unchanged"] != info["source_controls"]["rows"]):
        raise CheckFailed(f"Delta verification failed for {table}")
