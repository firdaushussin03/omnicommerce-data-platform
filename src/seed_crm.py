import argparse

from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

from config import load_crm_config
from database import create_database_engine
from generate_customers import generate_customers
from validate_customers import validate_customers
from load_customers import load_customers


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def seed_crm(
    customer_count: int,
    batch_size: int,
) -> None:

    # Load environment variables.
    load_dotenv(PROJECT_ROOT / ".env")

    # Read database configuration.
    config = load_crm_config()

    # Create database engine.
    engine = create_database_engine(
        config=config,
        drivername="mysql+mysqlconnector",
    )

    try:

        # Verify database connectivity.
        with engine.connect() as connection:

            connection.execute(text("SELECT 1"))

        print("PASS: MySQL connection successful.")

        # Generate synthetic customers.
        customers = generate_customers(customer_count)

        print(
            f"Generated customers: {len(customers):,}"
        )

        # Validate customers before loading.
        validate_customers(
            customers,
            expected_count=customer_count
        )

        # Load validated customers.
        result = load_customers(
            engine=engine,
            customers=customers,
            batch_size=batch_size,
        )

        # Verify database record count.
        with engine.connect() as connection:

            total_customers = connection.execute(
                text("SELECT COUNT(*) FROM customers")
            ).scalar_one()

        print("\nCRM seeding completed successfully.")
        print(f"Inserted: {result['inserted']:,}")
        print(f"Skipped: {result['skipped']:,}")
        print(f"Database total: {total_customers:,}")

    finally:

        engine.dispose()


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Seed OmniCommerce CRM customer data."
    )

    parser.add_argument(
        "--count",
        type=int,
        default=10000,
        help="Number of customers to generate.",
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Number of customers per loading batch.",
    )

    args = parser.parse_args()

    seed_crm(
        customer_count=args.count,
        batch_size=args.batch_size,
    )