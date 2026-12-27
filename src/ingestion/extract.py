"""Bounded reads through a caller-owned repeatable-read transaction."""

from decimal import Decimal
from hashlib import sha256

from reconciliation.comparisons import compare_records
from reconciliation.normalization import normalize_records
from source_accounts import TABLES

from .records import CheckFailed, FIELDS, columns, decode, encode, money, prepare


def relation(source, table):
    if table not in TABLES[source]:
        raise ValueError("Unexpected source table")
    return f"public.{table}" if source == "ecommerce" else table


def controls(connection, source, table):
    name = relation(source, table)
    key = FIELDS[table][0]
    extra = ""
    if table == "order_items":
        extra = ", SUM(quantity), SUM(quantity * unit_price)"
    elif table == "payments":
        extra = (", SUM(amount), "
                 "SUM(CASE WHEN payment_status = 'PAID' THEN amount ELSE 0 END)")
    result = connection.exec_driver_sql(
        f"SELECT COUNT(*), COUNT(DISTINCT {key}){extra} FROM {name}"
    ).one()
    count, unique = result[:2]
    if count == 0 or count != unique:
        raise CheckFailed("Expected a nonempty table with unique non-null keys")
    values = {"rows": count, "unique_keys": unique}
    if table == "order_items":
        values.update(units=result[2], merchandise_rm=money(result[3]))
    elif table == "payments":
        values.update(attempted_rm=money(result[2]), net_paid_rm=money(result[3]))
    return values


def pages(connection, source, table, size):
    name = relation(source, table)
    key = FIELDS[table][0]
    last = None
    while True:
        where = "" if last is None else f" WHERE {key} > %s"
        params = (size,) if last is None else (last, size)
        # Both project drivers use %s placeholders with exec_driver_sql.
        # SELECT * lets us reject unexpected columns, even on the first page.
        result = connection.exec_driver_sql(
            f"SELECT * FROM {name}{where} ORDER BY {key} LIMIT %s", params
        )
        if set(result.keys()) != set(FIELDS[table]):
            raise CheckFailed("Live columns differ from projection")
        rows = [prepare(table, row) for row in result.mappings()]
        if not rows:
            break
        yield rows
        last = rows[-1][key]
        if len(rows) < size:
            break


def reconcile_page(table, expected, actual):
    types = columns(table)
    key, *other = FIELDS[table]
    result = compare_records(
        normalize_records(expected, column_types=types),
        normalize_records(actual, column_types=types),
        key_columns=[key], compare_columns=other,
    )
    if not result["matches"]:
        raise CheckFailed("Page differs from source")
    return result["identical"]


def extract_table(connection, source, table, path, size):
    expected = controls(connection, source, table)
    digest = sha256()
    compared = 0
    batches = 0
    with path.open("x+b") as stream:
        for rows in pages(connection, source, table, size):
            offset = stream.tell()
            for row in rows:
                line = encode(table, row)
                digest.update(line)
                stream.write(line)
            # Read these bytes back before releasing the page of typed source rows.
            stream.flush()
            stream.seek(offset)
            landed = [decode(table, stream.readline()) for _ in rows]
            compared += reconcile_page(table, rows, landed)
            batches += 1
            if compared > expected["rows"]:
                raise CheckFailed("Too many rows")
    if compared != expected["rows"]:
        raise CheckFailed("Incomplete extraction")
    return {
        "dataset": table, "source": source, "file": f"{source}/{path.parent.name}/{path.name}",
        "columns": columns(table), "key": FIELDS[table][0],
        "source_controls": expected, "compared": compared, "pages": batches,
        "bytes": path.stat().st_size, "sha256": digest.hexdigest(),
    }


def inspect_file(path, table):
    """Reopen a closed artifact. Derive controls without relying on SQL totals."""
    digest = sha256()
    count = units = 0
    total = paid = Decimal("0.00")
    last = None
    with path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            row = decode(table, line)
            key = row[FIELDS[table][0]]
            # The six initial OmniCommerce identifiers use uppercase ASCII and digits.
            if not key or (last is not None and key <= last):
                raise CheckFailed("Blank, repeated or out-of-order primary key")
            last = key
            count += 1
            if table == "order_items":
                units += row["quantity"]
                total += row["quantity"] * row["unit_price"]
            elif table == "payments":
                total += row["amount"]
                if row["payment_status"] == "PAID":
                    paid += row["amount"]
    values = {"rows": count, "unique_keys": count}
    if table == "order_items":
        values.update(units=units, merchandise_rm=money(total))
    elif table == "payments":
        values.update(attempted_rm=money(total), net_paid_rm=money(paid))
    return values, digest.hexdigest()


def check_file(path, table, info):
    actual, digest = inspect_file(path, table)
    if (not actual["rows"] or info["compared"] != actual["rows"]
            or info["source_controls"] != actual or digest != info["sha256"]
            or path.stat().st_size != info["bytes"]):
        raise CheckFailed(f"Raw file verification failed for {table}")
    return actual
