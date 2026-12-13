from datetime import datetime, timedelta

import pytest

from faker import Faker

from malaysian_names import MalaysianNameProvider

from generate_customers import (
    CUSTOMER_REGISTRATION_START,
    CUSTOMER_REGISTRATION_END,
    generate_customers,
)


@pytest.mark.parametrize("count", [0, 1, 5, 100])
def test_generate_customers_returns_expected_count(count):

    customers = generate_customers(count)

    assert len(customers) == count


def test_generate_customers_returns_list():

    customers = generate_customers(5)

    assert isinstance(customers, list)


def test_customer_records_are_dictionaries():

    customers = generate_customers(5)

    for customer in customers:
        assert isinstance(customer, dict)


def test_customer_records_contain_required_fields():

    required_fields = {
        "customer_id",
        "full_name",
        "email",
        "created_at",
    }

    customers = generate_customers(5)

    for customer in customers:
        assert required_fields.issubset(customer.keys())


def test_customer_fields_are_nonempty_strings():

    customers = generate_customers(5)

    for customer in customers:
        for field in ("customer_id", "full_name", "email"):

            assert isinstance(customer[field], str)
            assert customer[field].strip()


def test_customer_id_format():

    customers = generate_customers(100)

    for number, customer in enumerate(customers, start=1):

        assert customer["customer_id"] == f"CUST{number:05d}"


def test_customer_email_format():

    customers = generate_customers(100)

    for customer in customers:

        expected_email = (
            f"{customer['customer_id'].lower()}@example.com"
        )

        assert customer["email"] == expected_email


def test_customer_ids_are_unique():

    customers = generate_customers(100)

    customer_ids = [
        customer["customer_id"]
        for customer in customers
    ]

    assert len(customer_ids) == len(set(customer_ids))


def test_customer_emails_are_unique():

    customers = generate_customers(100)

    emails = [
        customer["email"].casefold()
        for customer in customers
    ]

    assert len(emails) == len(set(emails))


def test_customer_generation_is_reproducible():

    first_batch = generate_customers(10)
    second_batch = generate_customers(10)

    assert first_batch == second_batch


@pytest.mark.parametrize("invalid_count", ["5", 5.5, True, None])
def test_invalid_customer_count_type(invalid_count):

    with pytest.raises(TypeError):
        generate_customers(invalid_count)


def test_negative_customer_count():

    with pytest.raises(
        ValueError,
        match="Customer count cannot be negative."
    ):
        generate_customers(-5)

def test_customer_names_include_local_naming_patterns():

    customers = generate_customers(100)

    names = [
        customer["full_name"]
        for customer in customers
    ]

    assert any(" bin " in name for name in names)

    assert any(" binti " in name for name in names)

    assert any(
        " a/l " in name or " a/p " in name
        for name in names
    )

    assert any(" anak " in name for name in names)


def test_customer_generation_is_prefix_stable():

    small_batch = generate_customers(5)

    large_batch = generate_customers(100)

    assert small_batch == large_batch[:5]

def test_customer_created_at_is_datetime():

    customers = generate_customers(100)

    assert all(
        isinstance(customer["created_at"], datetime)
        for customer in customers
    )


def test_customer_created_at_uses_utc():

    customers = generate_customers(100)

    for customer in customers:

        created_at = customer["created_at"]

        assert created_at.tzinfo is not None

        assert (
            created_at.utcoffset()
            == timedelta(0)
        )


def test_customer_created_at_within_period():

    customers = generate_customers(100)

    for customer in customers:

        assert (
            CUSTOMER_REGISTRATION_START
            <= customer["created_at"]
            < CUSTOMER_REGISTRATION_END
        )


def test_customer_created_at_has_second_precision():

    customers = generate_customers(100)

    assert all(
        customer["created_at"].microsecond == 0
        for customer in customers
    )


def test_customer_registration_dates_are_distributed():

    customers = generate_customers(1000)

    registration_months = {
        (
            customer["created_at"].year,
            customer["created_at"].month,
        )
        for customer in customers
    }

    assert len(registration_months) >= 12


def test_existing_customer_identities_are_preserved():

    # Reproduce the original name generation sequence.
    fake = Faker("en_MS")

    fake.add_provider(MalaysianNameProvider)

    fake.seed_instance(42)

    customers = generate_customers(100)

    for number, customer in enumerate(
        customers,
        start=1,
    ):

        expected_id = f"CUST{number:05d}"

        assert customer["customer_id"] == expected_id

        assert (
            customer["full_name"]
            == fake.malaysian_name()
        )

        assert (
            customer["email"]
            == f"{expected_id.lower()}@example.com"
        )