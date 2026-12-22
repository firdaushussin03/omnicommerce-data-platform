"""Read only the catalog metadata needed by the version 1 source contracts."""

import re


MYSQL_TABLES = """
    SELECT TABLE_NAME, TABLE_TYPE, ENGINE
    FROM information_schema.TABLES
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME IN ('customers', 'customer_addresses')
"""

MYSQL_COLUMNS = """
    SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT,
           EXTRA, GENERATION_EXPRESSION
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME IN ('customers', 'customer_addresses')
"""

MYSQL_CONSTRAINTS = """
    SELECT tc.TABLE_NAME, tc.CONSTRAINT_NAME, tc.CONSTRAINT_TYPE, tc.ENFORCED,
           k.COLUMN_NAME, k.REFERENCED_TABLE_SCHEMA, k.REFERENCED_TABLE_NAME,
           k.REFERENCED_COLUMN_NAME, r.DELETE_RULE, r.UPDATE_RULE, cc.CHECK_CLAUSE
    FROM information_schema.TABLE_CONSTRAINTS AS tc
    LEFT JOIN information_schema.KEY_COLUMN_USAGE AS k
      ON tc.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA AND tc.TABLE_NAME = k.TABLE_NAME
     AND tc.CONSTRAINT_NAME = k.CONSTRAINT_NAME AND tc.CONSTRAINT_TYPE <> 'CHECK'
    LEFT JOIN information_schema.REFERENTIAL_CONSTRAINTS AS r
      ON tc.CONSTRAINT_SCHEMA = r.CONSTRAINT_SCHEMA AND tc.TABLE_NAME = r.TABLE_NAME
     AND tc.CONSTRAINT_NAME = r.CONSTRAINT_NAME AND tc.CONSTRAINT_TYPE = 'FOREIGN KEY'
    LEFT JOIN information_schema.CHECK_CONSTRAINTS AS cc
      ON tc.CONSTRAINT_SCHEMA = cc.CONSTRAINT_SCHEMA
     AND tc.CONSTRAINT_NAME = cc.CONSTRAINT_NAME AND tc.CONSTRAINT_TYPE = 'CHECK'
    WHERE tc.TABLE_SCHEMA = DATABASE()
      AND tc.TABLE_NAME IN ('customers', 'customer_addresses')
    ORDER BY tc.TABLE_NAME, tc.CONSTRAINT_NAME, k.ORDINAL_POSITION
"""

MYSQL_INDEXES = """
    SELECT TABLE_NAME, INDEX_NAME, COLUMN_NAME, NON_UNIQUE, INDEX_TYPE,
           IS_VISIBLE, SUB_PART, COLLATION
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME IN ('customers', 'customer_addresses')
    ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX
"""

PG_TABLES = """
    SELECT relname, relkind::text FROM pg_class
    WHERE relnamespace = 'public'::regnamespace
      AND relname IN ('products', 'orders', 'order_items', 'payments')
"""

PG_COLUMNS = """
    SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod),
           a.attnotnull, pg_get_expr(d.adbin, d.adrelid),
           a.attidentity::text, a.attgenerated::text
    FROM pg_class AS c JOIN pg_attribute AS a ON a.attrelid = c.oid
    LEFT JOIN pg_attrdef AS d ON d.adrelid = c.oid AND d.adnum = a.attnum
    WHERE c.relnamespace = 'public'::regnamespace
      AND c.relname IN ('products', 'orders', 'order_items', 'payments')
      AND a.attnum > 0 AND NOT a.attisdropped
"""

PG_CONSTRAINTS = """
    SELECT c.relname, k.conname, k.convalidated, pg_get_constraintdef(k.oid)
    FROM pg_constraint AS k JOIN pg_class AS c ON c.oid = k.conrelid
    WHERE c.relnamespace = 'public'::regnamespace
      AND c.relname IN ('products', 'orders', 'order_items', 'payments')
      AND k.contype IN ('p', 'u', 'f', 'c', 'x')
"""

PG_INDEXES = """
    SELECT c.relname, x.relname, i.indisvalid, i.indisready, pg_get_indexdef(i.indexrelid)
    FROM pg_index AS i JOIN pg_class AS c ON c.oid = i.indrelid
    JOIN pg_class AS x ON x.oid = i.indexrelid
    WHERE c.relnamespace = 'public'::regnamespace
      AND c.relname IN ('products', 'orders', 'order_items', 'payments')
"""


def table_spec(kind):
    return {"kind": kind, "columns": {}, "constraints": {}, "indexes": {}}


def column_spec(data_type, required, default):
    value = data_type + (" NOT NULL" if required else " NULL")
    if default is not None:
        value += f" DEFAULT {default}"
    return value


def mysql_check(expression):
    """Normalize only the observed TRIM check against an empty literal."""
    # Some clients show a character set prefix or escaped quotes for empty strings.
    clause = (expression or "").replace("\\'\\'", "''").strip()
    match = re.fullmatch(
        r"\(?trim\(`?([a-zA-Z_0-9]+)`?\)\s*<>\s*(?:_\w+)?''\)?",
        clause, re.IGNORECASE,
    )
    if match:
        return f"CHECK (trim({match[1]}) <> '')"
    return f"CHECK {clause}"


def record_key(entries, name, definition):
    # The current CRM keys are single-column. Retain any additional key parts
    # so a change to a composite key cannot silently pass.
    if name in entries:
        definition = entries[name] + " | " + definition
    entries[name] = definition


def mysql_catalog(query, database):
    tables = {
        name: table_spec(f"{kind} {engine}")
        for name, kind, engine in query(MYSQL_TABLES)
    }
    for table, name, data_type, nullable, default, extra, generated in query(MYSQL_COLUMNS):
        value = column_spec(data_type, nullable == "NO", default)
        if extra and extra != "DEFAULT_GENERATED":
            value += f" {extra}"
        if generated:
            value += " GENERATED"
        tables[table]["columns"][name] = value

    for row in query(MYSQL_CONSTRAINTS):
        (table, name, kind, enforced, column, schema, parent, target,
         delete, update, clause) = row
        value = f"{kind} ({column})"
        if kind == "CHECK":
            value = mysql_check(clause)
        elif kind == "FOREIGN KEY":
            reference = parent if schema == database else f"{schema}.{parent}"
            value += f" REFERENCES {reference}({target}) ON DELETE {delete} ON UPDATE {update}"
        if enforced != "YES":
            value += " NOT ENFORCED"
        record_key(tables[table]["constraints"], name, value)

    for row in query(MYSQL_INDEXES):
        table, name, column, non_unique, method, visible, prefix, order = row
        key = column if prefix is None else f"{column}({prefix})"
        value = ("" if non_unique else "UNIQUE ") + f"{method} ({key})"
        if order == "D":
            value += " DESC"
        if visible != "YES":
            value += " INVISIBLE"
        record_key(tables[table]["indexes"], name, value)
    return tables


def postgres_catalog(query):
    tables = {
        name: table_spec("ordinary table" if kind == "r" else kind)
        for name, kind in query(PG_TABLES)
    }
    for row in query(PG_COLUMNS):
        table, name, data_type, required, default, identity, generated = row
        value = column_spec(data_type, required, default)
        if identity or generated:
            value += " IDENTITY OR GENERATED"
        tables[table]["columns"][name] = value
    for table, name, validated, definition in query(PG_CONSTRAINTS):
        if not validated:
            definition += " [unvalidated]"
        tables[table]["constraints"][name] = definition
    for table, name, valid, ready, definition in query(PG_INDEXES):
        if not valid or not ready:
            definition += f" [valid={valid}, ready={ready}]"
        tables[table]["indexes"][name] = definition
    return tables


def inspect_source(engine, source):
    """Use a fresh SQLAlchemy connection per database. No business rows are read."""
    dialects = {"crm": "mysql", "ecommerce": "postgresql"}
    if source not in dialects or engine.dialect.name != dialects[source]:
        raise ValueError("Unexpected source or database dialect.")
    with engine.connect() as connection:
        query = connection.exec_driver_sql
        if source == "crm":
            query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            query("START TRANSACTION READ ONLY")
            database = query("SELECT DATABASE()").scalar_one()
            if not database or database != engine.url.database:
                raise RuntimeError("Unexpected MySQL database.")
            return mysql_catalog(query, database)

        query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        query("SET LOCAL search_path = pg_catalog")
        query("SET LOCAL statement_timeout = '30s'")
        if query("SELECT current_database()").scalar_one() != engine.url.database:
            raise RuntimeError("Unexpected PostgreSQL database.")
        return postgres_catalog(query)
