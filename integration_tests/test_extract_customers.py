from datetime import datetime

import pytest

from sqlalchemy import text

from extract_customers import extract_customers
from generate_customers import generate_customers
from load_customers import load_customers


def fetch_source_records(engine):

    with engine.connect() as connection:

        result = connection.execute(
            text("""
                SELECT
                    customer_id,
                    full_name,
                    email,
                    created_at
                FROM customers
                ORDER BY customer_id
            """)
        )

        return [tuple(row) for row in result]


def test_extract_customers_from_mysql(
    clean_engine,
):

    customers = generate_customers(5)

    # Insert customers in reverse order.
    load_customers(
        clean_engine,
        list(reversed(customers)),
    )

    before = fetch_source_records(
        clean_engine
    )

    extracted = extract_customers(
        clean_engine
    )

    expected = [
        {
            "customer_id": customer["customer_id"],
            "created_at": customer["created_at"],
        }
        for customer in customers
    ]

    # Verify ordering, field selection and
    # timestamp normalization.
    assert extracted == expected

    # Verify the source records remain unchanged.
    assert (
        fetch_source_records(clean_engine)
        == before
    )

    # Verify repeated extraction is consistent.
    assert (
        extract_customers(clean_engine)
        == extracted
    )


def test_extract_rejects_empty_source(
    clean_engine,
):

    with pytest.raises(
        ValueError,
        match="No customer records available",
    ):

        extract_customers(clean_engine)


def test_extract_rejects_invalid_source_timestamp(
    clean_engine,
):

    customers = generate_customers(1)

    load_customers(
        clean_engine,
        customers,
    )

    # Simulate invalid data entering the source
    # through another application.
    with clean_engine.begin() as connection:

        connection.execute(
            text("""
                UPDATE customers
                SET created_at = :created_at
                WHERE customer_id = 'CUST00001'
            """),
            {
                "created_at": datetime(
                    2026, 11, 30
                ),
            },
        )

    before = fetch_source_records(
        clean_engine
    )

    with pytest.raises(
        ValueError,
        match="outside the registration period",
    ):

        extract_customers(clean_engine)

    assert (
        fetch_source_records(clean_engine)
        == before
    )


def test_extract_rejects_postgresql_engine(
    postgres_test_engine,
):

    with pytest.raises(
        ValueError,
        match="Customer extraction requires a MySQL engine",
    ):

        extract_customers(
            postgres_test_engine
        )