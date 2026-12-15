from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import Engine

from config import load_ecommerce_config
from database import create_database_engine


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DEVELOPMENT_TARGET = (
    "127.0.0.1",
    5439,
    "omnicommerce_ecommerce",
    "ecommerce_user",
)

DEVELOPMENT_IDENTITY = DEVELOPMENT_TARGET[2:]

ALLOWED_DATABASES = {
    DEVELOPMENT_IDENTITY,
    ("omnicommerce_ecommerce_test", "ecommerce_test_user"),
}


@contextmanager
def ecommerce_read_snapshot(
    engine: Engine,
    *,
    allowed_identities=None,
):
    """Open a guarded, consistent read-only PostgreSQL transaction."""

    if engine.dialect.name != "postgresql":
        raise ValueError(
            "Order item extraction requires PostgreSQL."
        )

    if allowed_identities is None:
        allowed_identities = ALLOWED_DATABASES

    with engine.begin() as connection:

        connection.execute(text("""
            SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
        """))

        connection.execute(
            text("SET LOCAL TIME ZONE 'UTC'")
        )

        identity = connection.execute(text("""
            SELECT current_database(), current_user
        """)).one()

        if tuple(identity) not in allowed_identities:
            raise RuntimeError(
                "Unexpected database identity."
            )

        yield connection


@contextmanager
def development_engine():
    """Create a guarded development PostgreSQL engine."""

    load_dotenv(PROJECT_ROOT / ".env")

    config = load_ecommerce_config()

    identity = (
        config.host,
        config.port,
        config.database,
        config.username,
    )

    if identity != DEVELOPMENT_TARGET:
        raise RuntimeError(
            "Unsafe development reconciliation target."
        )

    engine = create_database_engine(
        config=config,
        drivername="postgresql+psycopg",
    )

    try:
        with ecommerce_read_snapshot(
            engine,
            allowed_identities={DEVELOPMENT_IDENTITY},
        ):
            pass

        yield engine

    finally:
        engine.dispose()