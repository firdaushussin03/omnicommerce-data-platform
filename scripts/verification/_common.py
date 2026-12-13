"""Shared read-only setup for historical development verification scripts."""
import sys
from contextlib import contextmanager
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / 'src'))

from dotenv import load_dotenv
from sqlalchemy import text
from config import load_crm_config, load_ecommerce_config
from database import create_database_engine

TARGETS = {
    'crm': ('127.0.0.1', 3307, 'omnicommerce_crm', 'crm_user'),
    'ecommerce': ('127.0.0.1', 5439, 'omnicommerce_ecommerce', 'ecommerce_user'),
}

@contextmanager
def development_engine(system):
    load_dotenv(PROJECT_ROOT / '.env')
    if system == 'crm':
        config = load_crm_config()
        driver = 'mysql+mysqlconnector'
        identity_sql = 'SELECT DATABASE(), CURRENT_USER()'
    elif system == 'ecommerce':
        config = load_ecommerce_config()
        driver = 'postgresql+psycopg'
        identity_sql = 'SELECT current_database(), current_user'
    else:
        raise ValueError('Unsupported source system.')
    if (config.host, config.port, config.database, config.username) != TARGETS[system]:
        raise RuntimeError(f'Unsafe {system} database target.')
    engine = create_database_engine(config=config, drivername=driver)
    try:
        with engine.connect() as connection:
            database, user = connection.execute(text(identity_sql)).one()
            if system == 'crm':
                user = user.split('@', 1)[0]
            if (database, user) != (config.database, config.username):
                raise RuntimeError(f'Unexpected {system} database identity.')
        yield engine
    finally:
        engine.dispose()


def read_rows(engine, sql):
    with engine.connect() as connection:
        if engine.dialect.name == 'mysql':
            connection.exec_driver_sql('START TRANSACTION READ ONLY')
        else:
            connection.execute(text('SET TRANSACTION READ ONLY'))
            connection.execute(text("SET LOCAL TIME ZONE 'UTC'"))
        return [dict(row) for row in connection.execute(text(sql)).mappings()]


def reconcile(expected, stored, key, label):
    expected_index = {row[key]: row for row in expected}
    stored_index = {row[key]: row for row in stored}
    expected_ids = set(expected_index)
    stored_ids = set(stored_index)
    missing = expected_ids - stored_ids
    unexpected = stored_ids - expected_ids
    mismatched = {i for i in expected_ids & stored_ids if expected_index[i] != stored_index[i]}
    print(f'Expected {label}: {len(expected):,}')
    print(f'Stored {label}: {len(stored):,}')
    print(f'Missing {label}: {len(missing):,}')
    print(f'Unexpected {label}: {len(unexpected):,}')
    print(f'Mismatched {label}: {len(mismatched):,}')
    for name, ids in [('Missing', missing), ('Unexpected', unexpected), ('Mismatched', mismatched)]:
        if ids:
            print(f'{name} ID sample: {sorted(ids)[:5]}')
    for i in sorted(mismatched)[:5]:
        print(i, 'Expected:', expected_index[i], 'Stored:', stored_index[i])
    if (len(expected_index) != len(expected) or len(stored_index) != len(stored)
            or missing or unexpected or mismatched):
        raise RuntimeError(f'{label} reconciliation failed.')
    print(f'PASS: All stored {label} match the generated dataset.')
