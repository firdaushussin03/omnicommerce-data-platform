from datetime import datetime, timezone

import pytest

from extract_customers import (
    normalize_customer_references,
)


@pytest.fixture
def valid_rows():

    return [
        {
            "customer_id": "CUST00001",
            "created_at": datetime(
                2024, 6, 15, 8, 30
            ),
        },
        {
            "customer_id": "CUST00002",
            "created_at": datetime(
                2025, 7, 20, 10, 45
            ),
        },
    ]


def test_normalize_valid_customer_references(
    valid_rows,
):

    customers = normalize_customer_references(
        valid_rows
    )

    assert customers == [
        {
            "customer_id": "CUST00001",
            "created_at": datetime(
                2024, 6, 15, 8, 30,
                tzinfo=timezone.utc,
            ),
        },
        {
            "customer_id": "CUST00002",
            "created_at": datetime(
                2025, 7, 20, 10, 45,
                tzinfo=timezone.utc,
            ),
        },
    ]

    # Verify that the input was not modified.
    assert valid_rows[0]["created_at"].tzinfo is None


@pytest.mark.parametrize(
    "field",
    ["customer_id", "created_at"],
)
def test_missing_customer_reference_field(
    valid_rows,
    field,
):

    del valid_rows[0][field]

    with pytest.raises(ValueError):

        normalize_customer_references(
            valid_rows
        )


@pytest.mark.parametrize(
    "invalid_id",
    [None, "", "CUST123", "cust00001"],
)
def test_invalid_customer_id(
    valid_rows,
    invalid_id,
):

    valid_rows[0]["customer_id"] = invalid_id

    with pytest.raises(
        ValueError,
        match="Invalid customer ID",
    ):

        normalize_customer_references(
            valid_rows
        )


@pytest.mark.parametrize(
    "invalid_timestamp",
    [None, "2025-01-01"],
)
def test_invalid_timestamp_type(
    valid_rows,
    invalid_timestamp,
):

    valid_rows[0]["created_at"] = (
        invalid_timestamp
    )

    with pytest.raises(
        ValueError,
        match="created_at must be a datetime",
    ):

        normalize_customer_references(
            valid_rows
        )


def test_reject_timezone_aware_source_timestamp(
    valid_rows,
):

    valid_rows[0]["created_at"] = datetime(
        2025, 1, 1,
        tzinfo=timezone.utc,
    )

    with pytest.raises(
        ValueError,
        match="Expected a timezone-naive MySQL datetime",
    ):

        normalize_customer_references(
            valid_rows
        )


@pytest.mark.parametrize(
    "invalid_timestamp",
    [
        datetime(2023, 12, 31, 23, 59, 59),
        datetime(2026, 11, 1),
    ],
)
def test_timestamp_outside_registration_period(
    valid_rows,
    invalid_timestamp,
):

    valid_rows[0]["created_at"] = (
        invalid_timestamp
    )

    with pytest.raises(
        ValueError,
        match="outside the registration period",
    ):

        normalize_customer_references(
            valid_rows
        )


def test_reject_fractional_second_timestamp(
    valid_rows,
):

    valid_rows[0]["created_at"] = datetime(
        2025, 1, 1,
        microsecond=123456,
    )

    with pytest.raises(
        ValueError,
        match="Expected whole-second precision",
    ):

        normalize_customer_references(
            valid_rows
        )


def test_duplicate_customer_reference(
    valid_rows,
):

    valid_rows[1]["customer_id"] = (
        valid_rows[0]["customer_id"]
    )

    with pytest.raises(
        ValueError,
        match="Duplicate customer ID",
    ):

        normalize_customer_references(
            valid_rows
        )


def test_empty_customer_source():

    with pytest.raises(
        ValueError,
        match="No customer records available",
    ):

        normalize_customer_references([])