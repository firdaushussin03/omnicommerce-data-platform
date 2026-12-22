"""Check actual logins, privileges and initial seed counts. No write probes."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from source_accounts import PURPOSES, SOURCES, TABLES, login_name, source_session


SEED_COUNTS = {
    "customers": 10_000, "customer_addresses": 12_000,
    "products": 1_000, "orders": 100_000, "order_items": 245_070, "payments": 104_757,
}


def mysql_grants_ok(lines, purpose):
    """Accept just USAGE and the exact table grants issued by migration 001."""
    login = login_name("crm", purpose)
    wanted = {"SELECT", "INSERT"} if purpose == "app" else {"SELECT"}
    seen = set()
    for line in lines:
        line = line.replace("`", "").replace("'", "")
        if line == f"GRANT USAGE ON *.* TO {login}@%":
            continue
        match = re.fullmatch(
            r"GRANT ([A-Z, ]+) ON omnicommerce_crm\.([a-z_]+) TO " + login + "@%", line
        )
        if not match or set(match[1].split(", ")) != wanted:
            return False
        seen.add(match[2])
    return seen == set(TABLES["crm"])


def postgres_grants_ok(run, purpose):
    account = run("""
        SELECT NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
           AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
           AND NOT has_schema_privilege('public', 'CREATE')
           AND NOT has_database_privilege(current_database(), 'CREATE')
        FROM pg_roles AS r WHERE rolname=current_user
    """).scalar_one()
    if not account:
        return False
    rows = run("""
        SELECT c.relname,
               has_table_privilege(c.oid, 'SELECT'),
               has_table_privilege(c.oid, 'INSERT'),
               has_any_column_privilege(c.oid, 'INSERT'),
               has_table_privilege(c.oid, 'UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN')
                 OR has_any_column_privilege(c.oid, 'UPDATE, REFERENCES')
                 OR has_table_privilege(c.oid, 'SELECT WITH GRANT OPTION, INSERT WITH GRANT OPTION')
        FROM pg_class AS c
        WHERE c.relnamespace='public'::regnamespace AND c.relkind='r'
          AND c.relname IN ('products','orders','order_items','payments')
    """)
    write = purpose == "app"
    return {tuple(row) for row in rows} == {
        (name, True, write, write, False) for name in TABLES["ecommerce"]
    }


def verify(source, purpose):
    with source_session(source, purpose) as connection:
        run = connection.exec_driver_sql
        if source == "crm":
            allowed = mysql_grants_ok([row[0] for row in run("SHOW GRANTS")], purpose)
            schema = "omnicommerce_crm"
        else:
            allowed = postgres_grants_ok(run, purpose)
            schema = "public"
        if not allowed:
            print("FAIL | unexpected privileges")
            return False
        checks = []
        for table in TABLES[source]:
            # Both identifiers come exclusively from fixed source definitions.
            count = run(f"SELECT COUNT(*) FROM {schema}.{table}").scalar_one()
            print(f"  {table} | {count:,}")
            checks.append(count == SEED_COUNTS[table])
        return all(checks)


def main():
    code = 0
    for source in SOURCES:
        for purpose in PURPOSES:
            name = login_name(source, purpose)
            print(f"Checking {name}")
            try:
                ok = verify(source, purpose)
                print("PASS" if ok else "FAIL", name)
                if not ok:
                    code = max(code, 1)
            except Exception as error:
                print(f"ERROR {name} | {type(error).__name__}", file=sys.stderr)
                code = 2
    print("Source access", ("PASS", "FAIL", "ERROR")[code])
    return code


if __name__ == "__main__":
    raise SystemExit(main())
