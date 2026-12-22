"""Compare two state filters on one session-local copy of the CRM addresses."""

import re
import sys
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from _common import development_engine


TRIAL = "oc_address_state_trial"
INDEX = "idx_trial_state"
RUNS = 8
PREDICATE = "WHERE state = 'Selangor'"
IDENTITY = ("omnicommerce_crm", "crm_user")


def existing_indexes(connection):
    return [
        tuple(row) for row in connection.exec_driver_sql("""
            SELECT INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME, NON_UNIQUE, IS_VISIBLE
            FROM information_schema.STATISTICS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'customer_addresses'
            ORDER BY INDEX_NAME, SEQ_IN_INDEX
        """)
    ]


def root_ms(plan):
    """Read only the outer iterator's time to its final row in MySQL 8.4."""
    first_line = plan.strip().splitlines()[0]
    match = re.search(
        r"actual time=([0-9.eE+-]+?)\.\.([0-9.eE+-]+) rows=\S+ loops=1\)",
        first_line,
    )
    if not match:
        raise RuntimeError(f"Unexpected EXPLAIN ANALYZE root: {first_line}")
    return float(match.group(2))


def explain(connection, select):
    return connection.exec_driver_sql(
        "EXPLAIN ANALYZE FORMAT=TREE " + select
    ).scalar_one()


def results(connection, select):
    # Ordering is unspecified. Keep duplicates and compare every selected value.
    return sorted(tuple(row) for row in connection.exec_driver_sql(select))


def compare(connection, projection, expected):
    queries = {
        "ignored": f"SELECT {projection} FROM {TRIAL} IGNORE INDEX ({INDEX}) {PREDICATE}",
        "available": f"SELECT {projection} FROM {TRIAL} {PREDICATE}",
    }
    timings = {name: [] for name in queries}
    print(f"\nSELECT {projection} for Selangor")
    for name, query in queries.items():
        if results(connection, query) != expected:
            raise RuntimeError(f"Different result for {projection}, {name}.")
        # Display and discard a warm-up plan before recording the measurements.
        print(f"\n{name} (warm-up)")
        print(explain(connection, query))

    for turn in range(RUNS):
        # Alternate which plan goes first to balance measurement order.
        order = list(queries) if turn % 2 == 0 else list(reversed(queries))
        for name in order:
            timings[name].append(root_ms(explain(connection, queries[name])))

    print("\nMode       Runs     Min ms   Median ms     Max ms")
    for name, values in timings.items():
        print(f"{name:10} {len(values):4} {min(values):10.4f} "
              f"{median(values):11.4f} {max(values):10.4f}")
    print(f"PASS - Both modes match the source result ({len(expected):,} rows).")


def run(connection):
    if connection.dialect.name != "mysql":
        raise RuntimeError("MySQL required.")
    identity = connection.exec_driver_sql(
        "SELECT DATABASE(), SUBSTRING_INDEX(CURRENT_USER(), '@', 1)"
    ).one()
    if tuple(identity) != IDENTITY:
        raise RuntimeError("Unexpected CRM database or account.")

    original = existing_indexes(connection)
    if not original or any(row[2] == "state" for row in original):
        raise RuntimeError("Unexpected live index baseline. Review script 06.")

    # Read the source into memory in one statement. Avoid INSERT ... SELECT
    # taking source row locks. Only the five known columns are copied.
    rows = [tuple(row) for row in connection.exec_driver_sql("""
        SELECT address_id, customer_id, city, state, postcode
        FROM customer_addresses ORDER BY address_id
    """)]
    expected = results(connection, f"SELECT * FROM customer_addresses {PREDICATE}")
    if len(rows) != 12_000 or not 0 < len(expected) < len(rows):
        raise RuntimeError("Expected the initial CRM population and a selective filter.")
    connection.commit()
    print(f"Address rows: {len(rows):,}")
    print(f"Selangor rows: {len(expected):,} ({len(expected)/len(rows):.2%})")

    # Only after CREATE TEMPORARY succeeds can we alter the session-local copy.
    # MySQL DDL can commit implicitly. Cleanup uses DROP TEMPORARY explicitly.
    connection.exec_driver_sql(f"CREATE TEMPORARY TABLE {TRIAL} LIKE customer_addresses")
    try:
        connection.exec_driver_sql(f"ALTER TABLE {TRIAL} ADD INDEX {INDEX} (state)")
        insert = (
            f"INSERT INTO {TRIAL} (address_id, customer_id, city, state, postcode) "
            "VALUES (%s, %s, %s, %s, %s)"
        )
        for start in range(0, len(rows), 500):
            connection.exec_driver_sql(insert, rows[start:start + 500])
        connection.commit()
        if results(connection, f"SELECT * FROM {TRIAL}") != sorted(rows):
            raise RuntimeError("Temporary copy failed full-field verification.")
        print("PASS - Temporary copy matches the source snapshot.")
        compare(connection, "*", expected)
        compare(connection, "COUNT(*)", [(len(expected),)])
    finally:
        connection.rollback()
        connection.exec_driver_sql(f"DROP TEMPORARY TABLE IF EXISTS {TRIAL}")

    if existing_indexes(connection) != original:
        raise RuntimeError("Live address index definitions changed during the test.")
    print("\nPASS - Trial table removed. Live address index definitions unchanged.")


def main():
    with development_engine("crm") as engine:
        with engine.connect() as connection:
            run(connection)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        # Avoid exposing connection details, SQL parameters or address records.
        code = getattr(getattr(error, "orig", error), "errno", None)
        raise SystemExit(f"CRM experiment failed: {type(error).__name__}, errno={code}") from None
