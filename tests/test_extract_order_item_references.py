from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from extract_order_item_references import (
    extract_order_item_references,
    normalize_order_references,
    normalize_product_references,
)


@pytest.fixture
def valid_order():
    return {
        "order_id": "ORD000001",
        "order_date": datetime(
            2026, 9, 1, 13, 30, 34,
            tzinfo=timezone.utc,
        ),
    }


@pytest.fixture
def valid_product():
    return {
        "product_id": "PROD00001",
        "unit_price": Decimal("94.41"),
        "is_active": True,
        "created_at": datetime(
            2025, 8, 10, 20, 31, 57,
            tzinfo=timezone.utc,
        ),
    }


def test_normalize_valid_order(valid_order):
    assert normalize_order_references(
        [valid_order]
    ) == [valid_order]


def test_normalize_valid_product(valid_product):
    assert normalize_product_references(
        [valid_product]
    ) == [valid_product]


def test_normalize_order_timestamp_to_utc(valid_order):
    malaysia_timezone = timezone(timedelta(hours=8))

    row = {
        **valid_order,
        "order_date": datetime(
            2026, 9, 1, 21, 30, 34,
            tzinfo=malaysia_timezone,
        ),
    }

    result = normalize_order_references([row])

    assert result[0]["order_date"] == valid_order["order_date"]
    assert result[0]["order_date"].tzinfo == timezone.utc


def test_normalize_product_timestamp_to_utc(valid_product):
    malaysia_timezone = timezone(timedelta(hours=8))

    row = {
        **valid_product,
        "created_at": valid_product["created_at"].astimezone(
            malaysia_timezone
        ),
    }

    result = normalize_product_references([row])

    assert result[0]["created_at"] == valid_product["created_at"]
    assert result[0]["created_at"].tzinfo == timezone.utc


@pytest.mark.parametrize(
    "invalid_id",
    [None, "", "INVALID", "ORD000000", "ORD00001", 123],
)
def test_reject_invalid_order_id(valid_order, invalid_id):
    row = {**valid_order, "order_id": invalid_id}

    with pytest.raises(ValueError, match="Invalid order ID"):
        normalize_order_references([row])


@pytest.mark.parametrize(
    "invalid_id",
    [None, "", "INVALID", "PROD001", 123],
)
def test_reject_invalid_product_id(valid_product, invalid_id):
    row = {**valid_product, "product_id": invalid_id}

    with pytest.raises(ValueError, match="Invalid product ID"):
        normalize_product_references([row])


@pytest.mark.parametrize(
    "invalid_timestamp",
    [
        None,
        "2026-09-01",
        datetime(2026, 9, 1),
        datetime(
            2026, 9, 1,
            microsecond=100,
            tzinfo=timezone.utc,
        ),
    ],
)
def test_reject_invalid_order_timestamp(
    valid_order,
    invalid_timestamp,
):
    row = {
        **valid_order,
        "order_date": invalid_timestamp,
    }

    with pytest.raises(ValueError, match="order_date"):
        normalize_order_references([row])


@pytest.mark.parametrize(
    "invalid_timestamp",
    [
        None,
        "2025-01-01",
        datetime(2025, 1, 1),
        datetime(
            2025, 1, 1,
            microsecond=100,
            tzinfo=timezone.utc,
        ),
    ],
)
def test_reject_invalid_product_timestamp(
    valid_product,
    invalid_timestamp,
):
    row = {
        **valid_product,
        "created_at": invalid_timestamp,
    }

    with pytest.raises(ValueError, match="created_at"):
        normalize_product_references([row])


@pytest.mark.parametrize(
    "invalid_price",
    [
        None,
        94.41,
        "94.41",
        Decimal("-1.00"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("94.413"),
        Decimal("10000000000.00"),
    ],
)
def test_reject_invalid_price(valid_product, invalid_price):
    row = {**valid_product, "unit_price": invalid_price}

    with pytest.raises(ValueError, match="Invalid product price"):
        normalize_product_references([row])


@pytest.mark.parametrize(
    "valid_price",
    [
        Decimal("0.00"),
        Decimal("94.410"),
        Decimal("9999999999.99"),
    ],
)
def test_accept_valid_price(valid_product, valid_price):
    row = {**valid_product, "unit_price": valid_price}

    result = normalize_product_references([row])

    assert result[0]["unit_price"] == valid_price
    assert result[0]["unit_price"].as_tuple().exponent == -2


@pytest.mark.parametrize(
    "invalid_status",
    [None, 1, 0, "True", "False"],
)
def test_reject_invalid_activity_status(
    valid_product,
    invalid_status,
):
    row = {**valid_product, "is_active": invalid_status}

    with pytest.raises(
        ValueError,
        match="Invalid product activity status",
    ):
        normalize_product_references([row])


def test_preserve_inactive_product(valid_product):
    row = {**valid_product, "is_active": False}

    result = normalize_product_references([row])

    assert result[0]["is_active"] is False


def test_reject_duplicate_order_ids(valid_order):
    with pytest.raises(ValueError, match="Duplicate order ID"):
        normalize_order_references([
            valid_order,
            valid_order.copy(),
        ])


def test_reject_duplicate_product_ids(valid_product):
    with pytest.raises(ValueError, match="Duplicate product ID"):
        normalize_product_references([
            valid_product,
            valid_product.copy(),
        ])


def test_reject_empty_orders():
    with pytest.raises(ValueError, match="No order records"):
        normalize_order_references([])


def test_reject_empty_products():
    with pytest.raises(ValueError, match="No product records"):
        normalize_product_references([])


def test_reject_non_postgresql_engine():
    engine = SimpleNamespace(
        dialect=SimpleNamespace(name="mysql")
    )

    with pytest.raises(
        ValueError,
        match="requires a PostgreSQL engine",
    ):
        extract_order_item_references(engine)


def test_normalization_does_not_modify_input(
    valid_order,
    valid_product,
):
    original_order = valid_order.copy()
    original_product = valid_product.copy()

    normalize_order_references([valid_order])
    normalize_product_references([valid_product])

    assert valid_order == original_order
    assert valid_product == original_product