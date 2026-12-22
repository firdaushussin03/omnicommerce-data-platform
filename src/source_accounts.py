"""Dedicated development connections for future application and batch code."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from stat import S_ISREG

from config import DatabaseConfig


ACCOUNT_DIR = Path.home() / ".config" / "omnicommerce" / "development-v1"
# Pin endpoints independently of the existing administrator and seeder variables.
SOURCES = {
    "crm": (3307, "omnicommerce_crm", "mysql+mysqlconnector"),
    "ecommerce": (5439, "omnicommerce_ecommerce", "postgresql+psycopg"),
}
TABLES = {
    "crm": ("customers", "customer_addresses"),
    "ecommerce": ("products", "orders", "order_items", "payments"),
}
PURPOSES = ("app", "ingest")


def login_name(source, purpose):
    if source not in SOURCES or purpose not in PURPOSES:
        raise ValueError("Unknown source or purpose.")
    return f"oc_{source}_{purpose}"


def secret_path(source, purpose):
    return ACCOUNT_DIR / (login_name(source, purpose) + ".json")


def get_config(source, purpose):
    name = login_name(source, purpose)
    port, database, _ = SOURCES[source]
    path = secret_path(source, purpose)
    info = path.lstat()
    if (not S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise PermissionError("Expected a private account file owned by the current user.")
    values = json.loads(path.read_text(encoding="utf-8"))
    password = values.get("password")
    if values.get("username") != name or not isinstance(password, str) or not password:
        raise ValueError("Invalid local account file.")
    return DatabaseConfig("127.0.0.1", port, database, name, password)


def check_identity(connection, source, config):
    if source == "crm":
        sql = "SELECT DATABASE(), CURRENT_USER()"
        account = config.username + "@%"
    else:
        sql = "SELECT current_database(), current_user"
        account = config.username
    if tuple(connection.exec_driver_sql(sql).one()) != (config.database, account):
        raise RuntimeError("Unexpected server database or account.")


@contextmanager
def source_session(source, purpose="ingest"):
    """Open an identity-checked session. The ingestion default is read-only."""
    from database import create_database_engine

    config = get_config(source, purpose)
    engine = create_database_engine(config, SOURCES[source][2])
    try:
        with engine.begin() as connection:
            execute = connection.exec_driver_sql
            if purpose == "ingest":
                if source == "crm":
                    execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                    execute("START TRANSACTION READ ONLY")
                else:
                    execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            if source == "ecommerce":
                execute("SET LOCAL TIME ZONE 'UTC'")
            else:
                execute("SET SESSION time_zone = '+00:00'")
            check_identity(connection, source, config)
            yield connection
    finally:
        engine.dispose()
