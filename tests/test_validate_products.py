from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from generate_products import generate_products
from validate_products import validate_products


@pytest.fixture
def valid_products():

    return generate_products(3)


def test_valid_products(valid_products):

    validate_products(
        valid_products,
        expected_count=3,
    )


def test_empty_product_batch():

    validate_products([], expected_count=0)


@pytest.mark.parametrize(
    "invalid_batch",
    [None, {}, "products"],
)
def test_invalid_product_batch(invalid_batch):

    with pytest.raises(
        ValueError,
        match="Products must be a list",
    ):
        validate_products(invalid_batch)


def test_invalid_product_structure():

    with pytest.raises(
        ValueError,
        match="Product must be a dictionary",
    ):
        validate_products(["invalid"])


@pytest.mark.parametrize(
    "change",
    ["missing", "extra"],
)
def test_invalid_product_fields(
    valid_products,
    change,
):

    if change == "missing":

        del valid_products[0]["sku"]

    else:

        valid_products[0]["category"] = "Electronics"

    with pytest.raises(
        ValueError,
        match="Invalid product fields",
    ):
        validate_products(valid_products)


def test_incorrect_product_count(valid_products):

    with pytest.raises(
        ValueError,
        match="Expected 5 products",
    ):
        validate_products(
            valid_products,
            expected_count=5,
        )


@pytest.mark.parametrize(
    "invalid_count",
    [-1, 1.5, "3", True],
)
def test_invalid_expected_count(
    valid_products,
    invalid_count,
):

    with pytest.raises(
        ValueError,
        match="Expected count",
    ):
        validate_products(
            valid_products,
            expected_count=invalid_count,
        )


@pytest.mark.parametrize(
    "field,invalid_value,error_message",
    [
        (
            "product_id",
            "PROD123",
            "Invalid product ID",
        ),
        (
            "product_id",
            None,
            "Invalid product ID",
        ),
        (
            "sku",
            "elec-00001",
            "Invalid SKU",
        ),
        (
            "sku",
            "ELEC-1",
            "Invalid SKU",
        ),
        (
            "product_name",
            "   ",
            "Invalid product name",
        ),
        (
            "product_name",
            "A" * 201,
            "Invalid product name",
        ),
        (
            "unit_price",
            49.90,
            "Price must be Decimal",
        ),
        (
            "unit_price",
            Decimal("0.00"),
            "Price outside allowed range",
        ),
        (
            "unit_price",
            Decimal("-10.00"),
            "Price outside allowed range",
        ),
        (
            "unit_price",
            Decimal("NaN"),
            "Price must be finite",
        ),
        (
            "unit_price",
            Decimal("Infinity"),
            "Price must be finite",
        ),
        (
            "unit_price",
            Decimal("12.345"),
            "Price must have two decimal places",
        ),
        (
            "unit_price",
            Decimal("10000000000.00"),
            "Price outside allowed range",
        ),
        (
            "is_active",
            1,
            "Invalid activation status",
        ),
        (
            "created_at",
            datetime(2025, 1, 1),
            "created_at must be",
        ),
        (
            "updated_at",
            datetime(2025, 1, 1),
            "updated_at must be",
        ),
        (
            "updated_at",
            datetime(
                2024, 1, 1,
                tzinfo=timezone.utc,
            ),
            "Updated timestamp precedes creation",
        ),
        (
            "created_at",
            "2025-01-01",
            "created_at must be",
        ),
    ],
)
def test_invalid_product_values(
    valid_products,
    field,
    invalid_value,
    error_message,
):

    valid_products[0][field] = invalid_value

    with pytest.raises(
        ValueError,
        match=error_message,
    ):
        validate_products(valid_products)


@pytest.mark.parametrize(
    "field,error_message",
    [
        ("product_id", "Duplicate product ID"),
        ("sku", "Duplicate SKU"),
        ("product_name", "Duplicate product name"),
    ],
)
def test_duplicate_product_values(
    valid_products,
    field,
    error_message,
):

    duplicate_value = valid_products[0][field]

    if field == "product_name":

        duplicate_value = (
            f" {duplicate_value.upper()} "
        )

    valid_products[1][field] = duplicate_value

    with pytest.raises(
        ValueError,
        match=error_message,
    ):
        validate_products(valid_products)


def test_equivalent_timestamp_in_another_timezone(
    valid_products,
):

    malaysia_timezone = timezone(
        timedelta(hours=8)
    )

    valid_products[0]["updated_at"] = (
        valid_products[0]["created_at"]
        .astimezone(malaysia_timezone)
    )

    validate_products(valid_products)


def test_maximum_allowed_price(valid_products):

    valid_products[0]["unit_price"] = (
        Decimal("9999999999.99")
    )

    validate_products(valid_products)