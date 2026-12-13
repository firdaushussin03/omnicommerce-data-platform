from datetime import timedelta

import pytest

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from generate_customers import (
    CUSTOMER_REGISTRATION_START,
    CUSTOMER_REGISTRATION_END,
    generate_customers,
)

from load_customers import load_customers


def fetch_customers(engine):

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


def expected_rows(customers):

    return [
        (
            customer["customer_id"],
            customer["full_name"],
            customer["email"],
            customer["created_at"].replace(
                tzinfo=None
            ),
        )
        for customer in customers
    ]


# Test 1: Database connectivity.
def test_database_connection(test_engine):

    with test_engine.connect() as connection:

        result = connection.execute(
            text("SELECT 1")
        ).scalar_one()

    assert result == 1


# Test 2: First customer load.
def test_insert_new_customers(clean_engine):

    customers = generate_customers(5)

    result = load_customers(
        clean_engine,
        customers,
        batch_size=2,
    )

    assert result == {
        "inserted": 5,
        "skipped": 0,
    }

    assert fetch_customers(clean_engine) == expected_rows(
        customers
    )


# Test 3: Identical dataset rerun.
def test_identical_customer_load_is_idempotent(clean_engine):

    customers = generate_customers(5)

    load_customers(
        clean_engine,
        customers,
        batch_size=2,
    )

    result = load_customers(
        clean_engine,
        customers,
        batch_size=2,
    )

    assert result == {
        "inserted": 0,
        "skipped": 5,
    }

    assert fetch_customers(clean_engine) == expected_rows(
        customers
    )


# Test 4: Partially existing dataset.
def test_insert_only_missing_customers(clean_engine):

    initial_customers = generate_customers(3)

    load_customers(
        clean_engine,
        initial_customers,
        batch_size=2,
    )

    expanded_customers = generate_customers(5)

    result = load_customers(
        clean_engine,
        expanded_customers,
        batch_size=2,
    )

    assert result == {
        "inserted": 2,
        "skipped": 3,
    }

    assert fetch_customers(clean_engine) == expected_rows(
        expanded_customers
    )


# Test 5: Conflicting customer details.
def test_conflicting_customer_is_rejected(clean_engine):

    customers = generate_customers(1)

    load_customers(clean_engine, customers)

    conflicting_customers = generate_customers(1)

    conflicting_customers[0]["full_name"] = (
        "Different Customer Name"
    )

    with pytest.raises(
        ValueError,
        match="Conflicting customer data: CUST00001",
    ):

        load_customers(
            clean_engine,
            conflicting_customers,
        )

    assert fetch_customers(clean_engine) == expected_rows(
        customers
    )


# Test 6: Database unique email constraint.
def test_duplicate_email_is_rejected(clean_engine):

    customers = generate_customers(2)

    existing_customer = customers[0]

    load_customers(
        clean_engine,
        [existing_customer],
    )

    duplicate_email_customer = customers[1].copy()

    duplicate_email_customer["email"] = (
        existing_customer["email"]
    )

    with pytest.raises(IntegrityError):

        load_customers(
            clean_engine,
            [duplicate_email_customer],
        )

    assert fetch_customers(clean_engine) == expected_rows(
        [existing_customer]
    )


# Test 7: Rollback after a later batch fails.
def test_rollback_when_later_batch_fails(clean_engine):

    customers = generate_customers(3)

    existing_customer = customers[0]

    load_customers(
        clean_engine,
        [existing_customer],
    )

    valid_customer = customers[1]

    invalid_customer = customers[2].copy()

    invalid_customer["email"] = (
        existing_customer["email"]
    )

    with pytest.raises(IntegrityError):

        load_customers(
            clean_engine,
            [valid_customer, invalid_customer],
            batch_size=1,
        )

    assert fetch_customers(clean_engine) == expected_rows(
        [existing_customer]
    )


# Test 8: Empty customer batch.
def test_empty_customer_load(clean_engine):

    result = load_customers(
        clean_engine,
        [],
        batch_size=1000,
    )

    assert result == {
        "inserted": 0,
        "skipped": 0,
    }

    assert fetch_customers(clean_engine) == []

def test_conflicting_customer_timestamp_is_rejected(
    clean_engine,
):

    customers = generate_customers(1)

    load_customers(
        clean_engine,
        customers,
    )

    conflicting_customers = generate_customers(1)

    original_timestamp = customers[0]["created_at"]

    conflicting_customers[0]["created_at"] = (
        CUSTOMER_REGISTRATION_START
        if original_timestamp != CUSTOMER_REGISTRATION_START
        else CUSTOMER_REGISTRATION_END
        - timedelta(seconds=1)
    )

    with pytest.raises(
        ValueError,
        match="Conflicting customer data: CUST00001",
    ):
        load_customers(
            clean_engine,
            conflicting_customers,
        )

    assert (
        fetch_customers(clean_engine)
        == expected_rows(customers)
    )


def test_invalid_customer_timestamp_is_rejected(
    clean_engine,
):

    customers = generate_customers(2)

    customers[1]["created_at"] = None

    with pytest.raises(
        ValueError,
        match="created_at cannot be NULL.",
    ):
        load_customers(
            clean_engine,
            customers,
            batch_size=1,
        )

    assert fetch_customers(clean_engine) == []


def test_timestamp_conflict_rolls_back_earlier_batch(
    clean_engine,
):

    customers = generate_customers(2)

    existing_customer = customers[0]

    load_customers(
        clean_engine,
        [existing_customer],
    )

    conflicting_customer = existing_customer.copy()

    conflicting_customer["created_at"] = (
        CUSTOMER_REGISTRATION_START
        if existing_customer["created_at"]
        != CUSTOMER_REGISTRATION_START
        else CUSTOMER_REGISTRATION_END
        - timedelta(seconds=1)
    )

    incoming_customers = [
        customers[1],
        conflicting_customer,
    ]

    with pytest.raises(
        ValueError,
        match="Conflicting customer data: CUST00001",
    ):
        load_customers(
            clean_engine,
            incoming_customers,
            batch_size=1,
        )

    assert (
        fetch_customers(clean_engine)
        == expected_rows([existing_customer])
    )