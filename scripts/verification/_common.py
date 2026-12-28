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


def reconcile_datasets(*datasets):
    """Preserve the numbered commands while using one CLI and report format."""
    from reconciliation.run_reconciliation import main
    return max(main(["--dataset", name]) for name in datasets)
