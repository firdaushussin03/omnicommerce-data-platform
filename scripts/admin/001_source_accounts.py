"""Preview or provision four development logins. Never alter existing passwords."""

import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import source_accounts as accounts


def compose(*args, statement=None):
    result = subprocess.run(
        ["docker", "compose", *args], cwd=ROOT, input=statement,
        capture_output=True, text=True, timeout=45,
    )
    if result.returncode:
        raise RuntimeError("Compose or database command failed.")
    return result.stdout.strip()


# The container has the original root secret. Keep it out of command arguments,
# the host environment, the repository and captured program output.
MYSQL_CLIENT = r"""
set -eu
umask 077
: "${MYSQL_ROOT_PASSWORD:?Missing MySQL container root variable}"
file=$(mktemp /dev/shm/oc-client.XXXXXXXX)
trap 'rm -f "$file"' EXIT
case "$MYSQL_ROOT_PASSWORD" in *$'\n'*|*$'\r'*) exit 2 ;; esac
secret=${MYSQL_ROOT_PASSWORD//\\/\\\\}
secret=${secret//\"/\\\"}
printf '[client]\npassword="%s"\n' "$secret" > "$file"
mysql --defaults-extra-file="$file" --protocol=socket -u root \
  --batch --skip-column-names --database=omnicommerce_crm
"""


def mysql(statement):
    return compose("exec", "-T", "crm_db", "bash", "-c", MYSQL_CLIENT,
                   statement=statement + "\n")


def check_endpoint(service, internal, external):
    if compose("port", service, str(internal)) != f"127.0.0.1:{external}":
        raise RuntimeError("Wrong development port.")


def prepare_secret(source, purpose):
    name = accounts.login_name(source, purpose)
    path = accounts.secret_path(source, purpose)
    parent = path.parent
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if parent.is_symlink() or parent.stat().st_uid != os.getuid() or parent.stat().st_mode & 0o077:
        raise PermissionError("Unsafe credential directory.")
    if not path.exists():
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            json.dump({"username": name, "password": secrets.token_hex(32) + "Aa9!"}, f)
            f.flush()
            os.fsync(f.fileno())
    return accounts.get_config(source, purpose).password


def preflight(pg):
    check_endpoint("crm_db", 3306, 3307)
    check_endpoint("ecommerce_db", 5432, 5439)
    target = mysql("SELECT DATABASE(), SUBSTRING_INDEX(CURRENT_USER(),'@',1), "
                   "(SELECT COUNT(*) FROM information_schema.tables "
                   "WHERE table_schema=DATABASE() AND table_type='BASE TABLE' "
                   "AND table_name IN ('customers','customer_addresses'));")
    if target.split() != ["omnicommerce_crm", "root", "2"]:
        raise RuntimeError("Unexpected CRM identity or tables.")
    row = pg.execute("""
        SELECT current_database(), current_user, current_setting('is_superuser'),
               (SELECT count(*) FROM pg_tables WHERE schemaname='public'
                AND tablename IN ('orders','products','order_items','payments'))
    """).fetchone()
    if tuple(row) != ("omnicommerce_ecommerce", "ecommerce_user", "on", 4):
        raise RuntimeError("Unexpected e-commerce identity or tables.")
    existing = set()
    for source in accounts.SOURCES:
        for purpose in accounts.PURPOSES:
            name = accounts.login_name(source, purpose)
            if source == "crm":
                hosts = mysql(f"SELECT Host FROM mysql.user WHERE User='{name}';")
                if hosts and hosts != "%":
                    raise RuntimeError("Conflicting MySQL host account.")
                present = bool(hosts)
            else:
                present = pg.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=%s)", (name,)
                ).fetchone()[0]
            if present:
                existing.add(name)
                if not accounts.secret_path(source, purpose).is_file():
                    raise RuntimeError("Existing role has no matching local credential file.")
                # Authenticate before reusing any existing login. A partial MySQL
                # run can have created an account without database privileges.
                verify_existing(source, purpose)
            print(f"{name} | {'verified existing login' if present else 'new login'}")
    return existing


def verify_existing(source, purpose):
    if source == "crm":
        import mysql.connector
        cfg = accounts.get_config(source, purpose)
        client = mysql.connector.connect(
            host=cfg.host, port=cfg.port, user=cfg.username,
            password=cfg.password, connection_timeout=10,
        )
        try:
            with client.cursor() as cursor:
                cursor.execute("SELECT CURRENT_USER()")
                if cursor.fetchone()[0] != cfg.username + "@%":
                    raise RuntimeError("Unexpected MySQL login.")
        finally:
            client.close()
    else:
        with accounts.source_session(source, purpose):
            pass


def migration(dialect):
    path = ROOT / "sql" / "migrations" / dialect / "001_source_access.sql"
    return path.read_text(encoding="utf-8")


def apply_accounts(pg, existing):
    from psycopg import sql
    import re

    for purpose in accounts.PURPOSES:
        name = accounts.login_name("ecommerce", purpose)
        if name not in existing:
            password = prepare_secret("ecommerce", purpose)
            verifier = pg.pgconn.encrypt_password(password.encode(), name.encode(), b"scram-sha-256")
            pg.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                               "NOREPLICATION NOBYPASSRLS PASSWORD {}").format(
                sql.Identifier(name), sql.Literal(verifier.decode())))
    pg.execute(migration("postgresql"), prepare=False)
    pg.commit()
    print("PostgreSQL grants committed.")
    for purpose in accounts.PURPOSES:
        name = accounts.login_name("crm", purpose)
        if name not in existing:
            password = prepare_secret("crm", purpose)
            if not re.fullmatch(r"[a-f0-9]{64}Aa9!", password):
                raise ValueError("Expected a generated MySQL password.")
            mysql(f"CREATE USER '{name}'@'%' IDENTIFIED BY '{password}';")
    mysql(migration("mysql"))
    print("MySQL grants applied. Run the independent verification.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Create missing logins and apply grants")
    args = parser.parse_args()
    import psycopg
    from dotenv import load_dotenv
    from config import load_ecommerce_config

    load_dotenv(ROOT / ".env")
    cfg = load_ecommerce_config()
    if (cfg.host, cfg.port, cfg.database, cfg.username) != (
        "127.0.0.1", 5439, "omnicommerce_ecommerce", "ecommerce_user"
    ):
        raise RuntimeError("Unsafe e-commerce configuration.")
    print("APPLY" if args.apply else "PREVIEW", flush=True)
    with psycopg.connect(host=cfg.host, port=cfg.port, dbname=cfg.database,
                         user=cfg.username, password=cfg.password, connect_timeout=10) as pg:
        existing = preflight(pg)
        for db in ("postgresql", "mysql"):
            print(migration(db))
        if args.apply:
            apply_accounts(pg, existing)
        else:
            print("Preview complete. No accounts, permissions or local secrets changed.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Avoid exposing driver SQL, passwords, grant text or connection details.
        print(f"ERROR | {type(error).__name__} | check targets, accounts and runbook", file=sys.stderr)
        raise SystemExit(2)
