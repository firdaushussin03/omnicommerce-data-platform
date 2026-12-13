from datetime import datetime, timedelta, timezone

import pytest

from generate_customers import (
    CUSTOMER_REGISTRATION_START,
    CUSTOMER_REGISTRATION_END,
)

from validate_customers import validate_customers


@pytest.fixture
def valid_customers():

    return [
        {
            "customer_id": "CUST00001",
            "full_name": "Allison Hill",
            "email": "cust00001@example.com",
            "created_at": datetime(
                2024, 3, 15,
                tzinfo=timezone.utc,
            ),
        },
        {
            "customer_id": "CUST00002",
            "full_name": "Noah Rhodes",
            "email": "cust00002@example.com",
            "created_at": datetime(
                2025, 6, 20,
                tzinfo=timezone.utc,
            ),
        },
        {
            "customer_id": "CUST00003",
            "full_name": "Angie Henderson",
            "email": "cust00003@example.com",
            "created_at": datetime(
                2026, 9, 10,
                tzinfo=timezone.utc,
            ),
        },
    ]


# Positive validation.


def test_valid_customers(valid_customers):

    assert validate_customers(
        valid_customers,
        expected_count=3
    ) is None


def test_empty_customer_batch():

    assert validate_customers(
        [],
        expected_count=0
    ) is None


# Function argument validation.


def test_customers_must_be_list():

    with pytest.raises(
        TypeError,
        match="Customers must be a list."
    ):
        validate_customers({}, expected_count=0)


@pytest.mark.parametrize("invalid_count", ["3", 3.5, True, None])
def test_expected_count_must_be_integer(
    valid_customers,
    invalid_count
):

    with pytest.raises(
        TypeError,
        match="Expected count must be an integer."
    ):
        validate_customers(
            valid_customers,
            expected_count=invalid_count
        )


def test_negative_expected_count(valid_customers):

    with pytest.raises(
        ValueError,
        match="Expected count cannot be negative."
    ):
        validate_customers(valid_customers, expected_count=-1)


# Record count and structure.


def test_incorrect_record_count(valid_customers):

    valid_customers.pop()

    with pytest.raises(
        ValueError,
        match="Expected 3 customers, but received 2."
    ):
        validate_customers(valid_customers, expected_count=3)


def test_invalid_customer_structure(valid_customers):

    valid_customers[2] = "Invalid record"

    with pytest.raises(
        ValueError,
        match="Customer row 3: Record must be a dictionary."
    ):
        validate_customers(valid_customers, expected_count=3)


# Required-field validation.


@pytest.mark.parametrize(
    "field",
    [
        "customer_id",
        "full_name",
        "email",
        "created_at",
    ]
)
def test_missing_required_field(valid_customers, field):

    del valid_customers[2][field]

    with pytest.raises(
        ValueError,
        match=f"Customer row 3: {field} is missing."
    ):
        validate_customers(valid_customers, expected_count=3)


@pytest.mark.parametrize(
    "field",
    [
        "customer_id",
        "full_name",
        "email",
        "created_at",
    ]
)
def test_null_required_field(valid_customers, field):

    valid_customers[2][field] = None

    with pytest.raises(
        ValueError,
        match=f"Customer row 3: {field} cannot be NULL."
    ):
        validate_customers(valid_customers, expected_count=3)


@pytest.mark.parametrize(
    "invalid_value",
    [12345, 12.5, True, [], {}]
)
def test_incorrect_field_type(valid_customers, invalid_value):

    valid_customers[2]["full_name"] = invalid_value

    expected_message = (
        "Customer row 3: full_name must be a string, "
        f"received {type(invalid_value).__name__}."
    )

    with pytest.raises(ValueError, match=expected_message):
        validate_customers(valid_customers, expected_count=3)


@pytest.mark.parametrize("empty_value", ["", "   ", "\t", "\n"])
def test_empty_required_field(valid_customers, empty_value):

    valid_customers[2]["full_name"] = empty_value

    with pytest.raises(
        ValueError,
        match="Customer row 3: full_name cannot be empty."
    ):
        validate_customers(valid_customers, expected_count=3)


# Maximum-length validation.


@pytest.mark.parametrize(
    "field,max_length",
    [
        ("customer_id", 20),
        ("full_name", 150),
        ("email", 255),
    ]
)
def test_maximum_field_length(
    valid_customers,
    field,
    max_length
):

    valid_customers[2][field] = "A" * (max_length + 1)

    with pytest.raises(
        ValueError,
        match=(
            f"Customer row 3: {field} "
            f"exceeds {max_length} characters."
        )
    ):
        validate_customers(valid_customers, expected_count=3)


# Format validation.


@pytest.mark.parametrize(
    "invalid_id",
    ["ABC00001", "CUST123", "cust00001", "CUSTABCDE"]
)
def test_invalid_customer_id_format(
    valid_customers,
    invalid_id
):

    valid_customers[2]["customer_id"] = invalid_id

    with pytest.raises(
        ValueError,
        match="Customer row 3: Invalid customer ID format:"
    ):
        validate_customers(valid_customers, expected_count=3)


@pytest.mark.parametrize(
    "invalid_email",
    [
        "customer",
        "customer@example",
        "customer@@example.com",
        "customer @example.com",
    ]
)
def test_invalid_email_format(
    valid_customers,
    invalid_email
):

    valid_customers[2]["email"] = invalid_email

    with pytest.raises(
        ValueError,
        match="Customer row 3: Invalid email format."
    ):
        validate_customers(valid_customers, expected_count=3)


# Duplicate validation.


def test_duplicate_customer_id(valid_customers):

    valid_customers[2]["customer_id"] = (
        valid_customers[0]["customer_id"]
    )

    with pytest.raises(ValueError) as exc_info:

        validate_customers(valid_customers, expected_count=3)

    assert str(exc_info.value) == (
        "Customer row 3: Duplicate customer ID: CUST00001. "
        "First appeared in row 1."
    )


def test_duplicate_email(valid_customers):

    valid_customers[2]["email"] = valid_customers[0]["email"]

    with pytest.raises(ValueError) as exc_info:

        validate_customers(valid_customers, expected_count=3)

    assert str(exc_info.value) == (
        "Customer row 3: Duplicate email. "
        "First appeared in row 1."
    )


def test_case_insensitive_duplicate_email(valid_customers):

    valid_customers[2]["email"] = (
        valid_customers[0]["email"].upper()
    )

    with pytest.raises(ValueError) as exc_info:

        validate_customers(valid_customers, expected_count=3)

    assert str(exc_info.value) == (
        "Customer row 3: Duplicate email. "
        "First appeared in row 1."
    )

@pytest.mark.parametrize(
    "invalid_value",
    ["2025-01-01", 123, True, [], {}],
)
def test_created_at_must_be_datetime(
    valid_customers,
    invalid_value,
):

    valid_customers[2]["created_at"] = invalid_value

    with pytest.raises(
        ValueError,
        match="created_at must be a datetime.",
    ):
        validate_customers(
            valid_customers,
            expected_count=3,
        )


def test_created_at_must_be_timezone_aware(
    valid_customers,
):

    valid_customers[2]["created_at"] = datetime(
        2025, 1, 1
    )

    with pytest.raises(
        ValueError,
        match="created_at must be timezone-aware.",
    ):
        validate_customers(
            valid_customers,
            expected_count=3,
        )


def test_created_at_must_use_utc(
    valid_customers,
):

    valid_customers[2]["created_at"] = datetime(
        2025, 1, 1,
        tzinfo=timezone(timedelta(hours=8)),
    )

    with pytest.raises(
        ValueError,
        match="created_at must use UTC.",
    ):
        validate_customers(
            valid_customers,
            expected_count=3,
        )


def test_created_at_must_have_second_precision(
    valid_customers,
):

    valid_customers[2]["created_at"] = datetime(
        2025, 1, 1,
        microsecond=123456,
        tzinfo=timezone.utc,
    )

    with pytest.raises(
        ValueError,
        match="created_at must have whole-second precision.",
    ):
        validate_customers(
            valid_customers,
            expected_count=3,
        )


@pytest.mark.parametrize(
    "invalid_timestamp",
    [
        CUSTOMER_REGISTRATION_START
        - timedelta(seconds=1),

        CUSTOMER_REGISTRATION_END,

        CUSTOMER_REGISTRATION_END
        + timedelta(seconds=1),
    ],
)
def test_created_at_outside_registration_period(
    valid_customers,
    invalid_timestamp,
):

    valid_customers[2]["created_at"] = invalid_timestamp

    with pytest.raises(
        ValueError,
        match="created_at is outside the registration period.",
    ):
        validate_customers(
            valid_customers,
            expected_count=3,
        )


@pytest.mark.parametrize(
    "valid_timestamp",
    [
        CUSTOMER_REGISTRATION_START,

        CUSTOMER_REGISTRATION_END
        - timedelta(seconds=1),
    ],
)
def test_created_at_valid_period_boundaries(
    valid_customers,
    valid_timestamp,
):

    valid_customers[2]["created_at"] = valid_timestamp

    assert validate_customers(
        valid_customers,
        expected_count=3,
    ) is None