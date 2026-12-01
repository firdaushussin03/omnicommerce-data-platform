
import argparse

from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

from config import load_crm_config
from database import create_database_engine
from generate_customers import generate_customers
from validate_customers import validate_customers
from load_customers import load_customers

from generate_customer_addresses import (
    generate_customer_addresses,
)
from load_customer_addresses import (
    load_customer_addresses,
    validate_address_batch,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def seed_crm(
    customer_count: int,
    batch_size: int,
    address_count: int | None = None,
) -> None:

    # Validate seeding parameters.
    if type(customer_count) is not int or customer_count <= 0:
        raise ValueError(
            "Customer count must be a positive integer."
        )

    if type(batch_size) is not int or batch_size <= 0:
        raise ValueError(
            "Batch size must be a positive integer."
        )

    # Default: 20% of customers receive a second address.
    if address_count is None:
        address_count = customer_count + customer_count // 5

    if type(address_count) is not int:
        raise ValueError(
            "Address count must be an integer."
        )

    if not customer_count <= address_count <= customer_count * 2:
        raise ValueError(
            "Address count must allow one or two "
            "addresses per customer."
        )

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

        # Validate customers.
        validate_customers(
            customers,
            expected_count=customer_count,
        )

        print("PASS: Customer validation successful.")

        # Extract IDs from the generated customers.
        customer_ids = [
            customer["customer_id"]
            for customer in customers
        ]

        # Generate customer addresses.
        addresses = generate_customer_addresses(
            customer_ids=customer_ids,
            address_count=address_count,
        )

        # Validate database-specific address requirements.
        validate_address_batch(addresses)

        print(
            f"Generated addresses: {len(addresses):,}"
        )

        print("PASS: Address validation successful.")

        # Load the parent table first.
        customer_result = load_customers(
            engine=engine,
            customers=customers,
            batch_size=batch_size,
        )

        print("PASS: Customer loading successful.")

        # Load the child table after customers exist.
        address_result = load_customer_addresses(
            engine=engine,
            addresses=addresses,
            batch_size=batch_size,
        )

        print("PASS: Address loading successful.")

        # Verify database record counts.
        with engine.connect() as connection:

            total_customers = connection.execute(
                text("SELECT COUNT(*) FROM customers")
            ).scalar_one()

            total_addresses = connection.execute(
                text(
                    "SELECT COUNT(*) FROM customer_addresses"
                )
            ).scalar_one()

        # Display final summary.
        print("\nCRM seeding completed successfully.")

        print("\nCustomers")
        print(
            f"  Inserted: {customer_result['inserted']:,}"
        )
        print(
            f"  Skipped: {customer_result['skipped']:,}"
        )
        print(
            f"  Database total: {total_customers:,}"
        )

        print("\nCustomer addresses")
        print(
            f"  Inserted: {address_result['inserted']:,}"
        )
        print(
            f"  Skipped: {address_result['skipped']:,}"
        )
        print(
            f"  Database total: {total_addresses:,}"
        )

    finally:

        engine.dispose()


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Seed OmniCommerce CRM source data."
    )

    parser.add_argument(
        "--count",
        type=int,
        default=10000,
        help="Number of customers to generate.",
    )

    parser.add_argument(
        "--address-count",
        type=int,
        default=None,
        help=(
            "Number of addresses to generate. "
            "Defaults to the customer count plus "
            "20 percent, rounded down."
        ),
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Number of records per loading batch.",
    )

    args = parser.parse_args()

    seed_crm(
        customer_count=args.count,
        batch_size=args.batch_size,
        address_count=args.address_count,
    )
