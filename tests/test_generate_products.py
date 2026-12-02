from datetime import timedelta, timezone
from decimal import Decimal

import pytest

from generate_products import (
    CATALOG_AS_OF,
    generate_products,
    load_product_candidates,
)


def test_load_product_candidates():

    candidates = load_product_candidates()

    assert len(candidates) == 1280

    names = {
        candidate.product_name
        for candidate in candidates
    }

    assert len(names) == len(candidates)


@pytest.mark.parametrize(
    "product_count",
    [0, 1, 10, 1000],
)
def test_generate_correct_product_count(product_count):

    products = generate_products(product_count)

    assert isinstance(products, list)
    assert len(products) == product_count


def test_product_identifiers_are_unique():

    products = generate_products(1000)

    for field in [
        "product_id",
        "sku",
        "product_name",
    ]:

        values = [
            product[field]
            for product in products
        ]

        assert len(values) == len(set(values))


def test_product_ids_and_fields():

    products = generate_products(100)

    expected_fields = {
        "product_id",
        "sku",
        "product_name",
        "unit_price",
        "is_active",
        "created_at",
        "updated_at",
    }

    for index, product in enumerate(
        products,
        start=1,
    ):

        assert set(product) == expected_fields

        assert (
            product["product_id"]
            == f"PROD{index:05d}"
        )

        assert type(product["is_active"]) is bool

        assert len(product["product_id"]) <= 20
        assert len(product["sku"]) <= 50
        assert len(product["product_name"]) <= 200


def test_product_prices_and_skus():

    candidates = {
        candidate.product_name: candidate
        for candidate in load_product_candidates()
    }

    products = generate_products(1000)

    for index, product in enumerate(
        products,
        start=1,
    ):

        candidate = candidates[
            product["product_name"]
        ]

        price = product["unit_price"]

        assert isinstance(price, Decimal)
        assert price.is_finite()
        assert price > Decimal("0.00")
        assert price.as_tuple().exponent == -2

        minimum = Decimal(
            candidate.min_price_cents
        ).scaleb(-2)

        maximum = Decimal(
            candidate.max_price_cents
        ).scaleb(-2)

        assert minimum <= price <= maximum

        assert (
            product["sku"]
            == f"{candidate.sku_prefix}-{index:05d}"
        )


def test_product_timestamps():

    products = generate_products(1000)

    earliest_date = (
        CATALOG_AS_OF - timedelta(days=365)
    )

    for product in products:

        created_at = product["created_at"]
        updated_at = product["updated_at"]

        assert created_at.tzinfo == timezone.utc
        assert updated_at.tzinfo == timezone.utc

        assert earliest_date <= created_at
        assert created_at < CATALOG_AS_OF

        assert updated_at == created_at


def test_product_activation_distribution():

    products = generate_products(1000)

    active_count = sum(
        product["is_active"]
        for product in products
    )

    inactive_count = (
        len(products) - active_count
    )

    assert active_count == 950
    assert inactive_count == 50


def test_product_generation_is_reproducible():

    first_run = generate_products(
        product_count=100,
        seed=42,
    )

    second_run = generate_products(
        product_count=100,
        seed=42,
    )

    assert first_run == second_run


def test_product_generation_is_prefix_stable():

    small_dataset = generate_products(
        product_count=10,
        seed=42,
    )

    large_dataset = generate_products(
        product_count=1000,
        seed=42,
    )

    assert small_dataset == large_dataset[:10]


@pytest.mark.parametrize(
    "invalid_count",
    [-1, 1.5, "5", True, None],
)
def test_invalid_product_count(invalid_count):

    with pytest.raises(ValueError):

        generate_products(invalid_count)


def test_product_count_exceeds_catalog_capacity():

    capacity = len(load_product_candidates())

    with pytest.raises(
        ValueError,
        match="unique product combinations",
    ):

        generate_products(capacity + 1)


@pytest.mark.parametrize(
    "invalid_seed",
    [True, "42", 4.2, None],
)
def test_invalid_product_seed(invalid_seed):

    with pytest.raises(
        ValueError,
        match="Seed must be an integer",
    ):

        generate_products(
            product_count=10,
            seed=invalid_seed,
        )