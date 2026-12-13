
import pytest

from sqlalchemy import text

from config import (
    load_crm_config,
    load_ecommerce_config,
)
from database import create_database_engine


@pytest.fixture(scope="session")
def test_engine():

    test_environment = {
        "CRM_DB_HOST": "127.0.0.1",
        "CRM_DB_PORT": "3308",
        "CRM_DB_NAME": "omnicommerce_crm_test",
        "CRM_DB_USER": "crm_test_user",
        "CRM_DB_PASSWORD": "crm_test_password",
    }

    config = load_crm_config(test_environment)

    engine = create_database_engine(
        config=config,
        drivername="mysql+mysqlconnector",
    )

    try:

        with engine.connect() as connection:

            actual_database = connection.execute(
                text("SELECT DATABASE()")
            ).scalar_one()

            if actual_database != "omnicommerce_crm_test":

                raise RuntimeError(
                    "Unsafe database target. "
                    "Integration tests cancelled."
                )

        yield engine

    finally:

        engine.dispose()


def reset_crm_tables(engine) -> None:
    """Remove test records in foreign key dependency order."""

    with engine.begin() as connection:

        # Delete child records first.
        connection.execute(
            text("DELETE FROM customer_addresses")
        )

        # Delete parent records second.
        connection.execute(
            text("DELETE FROM customers")
        )


@pytest.fixture
def clean_engine(test_engine):

    # Prepare empty tables before each test.
    reset_crm_tables(test_engine)

    try:

        yield test_engine

    finally:

        # Remove records created during the test.
        reset_crm_tables(test_engine)

@pytest.fixture(scope="session")
def postgres_test_engine():

    test_environment = {
        "ECOMMERCE_DB_HOST": "127.0.0.1",
        "ECOMMERCE_DB_PORT": "5440",
        "ECOMMERCE_DB_NAME": "omnicommerce_ecommerce_test",
        "ECOMMERCE_DB_USER": "ecommerce_test_user",
        "ECOMMERCE_DB_PASSWORD": "ecommerce_test_password",
    }

    config = load_ecommerce_config(
        test_environment
    )

    if (
        config.host != "127.0.0.1"
        or config.port != 5440
        or config.database != "omnicommerce_ecommerce_test"
    ):
        raise RuntimeError(
            "Unsafe PostgreSQL test database configuration."
        )

    engine = create_database_engine(
        config=config,
        drivername="postgresql+psycopg",
    )

    try:

        with engine.connect() as connection:

            database = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            username = connection.execute(
                text("SELECT current_user")
            ).scalar_one()

            if (
                database != "omnicommerce_ecommerce_test"
                or username != "ecommerce_test_user"
            ):
                raise RuntimeError(
                    "Unsafe PostgreSQL database target. "
                    "Integration tests cancelled."
                )

        yield engine

    finally:

        engine.dispose()


def reset_ecommerce_tables(engine) -> None:
    """Remove test records in foreign key dependency order."""

    with engine.begin() as connection:

        database = connection.execute(
            text("SELECT current_database()")
        ).scalar_one()

        username = connection.execute(
            text("SELECT current_user")
        ).scalar_one()

        if (
            database != "omnicommerce_ecommerce_test"
            or username != "ecommerce_test_user"
        ):
            raise RuntimeError(
                "Unsafe database target. "
                "Cleanup cancelled."
            )

        # Delete child records first.
        connection.execute(
            text("DELETE FROM public.payments")
        )

        connection.execute(
            text("DELETE FROM public.order_items")
        )

        # Delete parent records afterward.
        connection.execute(
            text("DELETE FROM public.orders")
        )

        connection.execute(
            text("DELETE FROM public.products")
        )


@pytest.fixture
def clean_postgres_engine(postgres_test_engine):

    reset_ecommerce_tables(postgres_test_engine)

    try:

        yield postgres_test_engine

    finally:

        reset_ecommerce_tables(postgres_test_engine)