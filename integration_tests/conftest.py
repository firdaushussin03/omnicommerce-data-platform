
import pytest

from sqlalchemy import text

from config import load_crm_config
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
