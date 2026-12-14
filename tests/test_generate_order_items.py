from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import random

import pytest

from generate_order_items import (
    build_product_weights,
    generate_order_items,
    select_distinct_products,
)


@pytest.fixture
def orders():
    return [
        {
            "order_id": f"ORD{number:06d}",
            "order_date": datetime(
                2026, 6, 1,
                tzinfo=timezone.utc,
            ),
        }
        for number in range(1, 101)
    ]


@pytest.fixture
def products():
    return [
        {
            "product_id": f"PROD{number:05d}",
            "unit_price": Decimal("10.00") * number,
            "is_active": True,
            "created_at": datetime(
                2025, 1, 1,
                tzinfo=timezone.utc,
            ),
        }
        for number in range(1, 11)
    ]


def test_every_order_has_items(orders, products):
    items = generate_order_items(orders, products)

    expected_ids = {
        order["order_id"]
        for order in orders
    }

    actual_ids = {
        item["order_id"]
        for item in items
    }

    assert actual_ids == expected_ids


def test_order_item_count_bounds(orders, products):
    items = generate_order_items(orders, products)

    counts = Counter(
        item["order_id"]
        for item in items
    )

    assert len(orders) <= len(items) <= len(orders) * 5

    assert all(
        1 <= count <= 5
        for count in counts.values()
    )


def test_sequential_unique_item_ids(orders, products):
    items = generate_order_items(orders, products)

    actual_ids = [
        item["order_item_id"]
        for item in items
    ]

    expected_ids = [
        f"OIT{number:06d}"
        for number in range(1, len(items) + 1)
    ]

    assert actual_ids == expected_ids


def test_exact_output_fields(orders, products):
    items = generate_order_items(orders, products)

    expected_fields = {
        "order_item_id",
        "order_id",
        "product_id",
        "quantity",
        "unit_price",
    }

    assert all(
        set(item) == expected_fields
        for item in items
    )


def test_no_duplicate_products_per_order(
    orders,
    products,
):
    items = generate_order_items(orders, products)

    pairs = {
        (item["order_id"], item["product_id"])
        for item in items
    }

    assert len(pairs) == len(items)


def test_quantities_are_valid_integers(
    orders,
    products,
):
    items = generate_order_items(orders, products)

    assert all(
        type(item["quantity"]) is int
        and 1 <= item["quantity"] <= 4
        for item in items
    )


def test_transaction_prices_match_catalog(
    orders,
    products,
):
    items = generate_order_items(orders, products)

    prices = {
        product["product_id"]: product["unit_price"]
        for product in products
    }

    for item in items:
        assert isinstance(item["unit_price"], Decimal)

        assert (
            item["unit_price"]
            == prices[item["product_id"]]
        )


def test_zero_price_is_preserved(orders, products):
    product = {
        **products[0],
        "unit_price": Decimal("0.00"),
    }

    items = generate_order_items(
        orders[:1],
        [product],
    )

    assert items[0]["unit_price"] == Decimal("0.00")


def test_excludes_inactive_products(
    orders,
    products,
):
    products[0]["is_active"] = False

    items = generate_order_items(orders, products)

    assert all(
        item["product_id"] != products[0]["product_id"]
        for item in items
    )


def test_reject_all_inactive_products(
    orders,
    products,
):
    inactive_products = [
        {**product, "is_active": False}
        for product in products
    ]

    with pytest.raises(
        ValueError,
        match="No active products",
    ):
        generate_order_items(
            orders,
            inactive_products,
        )


def test_excludes_products_created_after_order(
    orders,
    products,
):
    early_product = products[0]

    future_product = {
        **products[1],
        "created_at": datetime(
            2026, 7, 1,
            tzinfo=timezone.utc,
        ),
    }

    items = generate_order_items(
        orders[:1],
        [early_product, future_product],
    )

    assert len(items) == 1

    assert (
        items[0]["product_id"]
        == early_product["product_id"]
    )


def test_product_created_at_order_time_is_eligible(
    orders,
    products,
):
    product = {
        **products[0],
        "created_at": orders[0]["order_date"],
    }

    items = generate_order_items(
        orders[:1],
        [product],
    )

    assert len(items) == 1


def test_reject_order_without_eligible_products(
    orders,
    products,
):
    future_products = [
        {
            **product,
            "created_at": datetime(
                2026, 7, 1,
                tzinfo=timezone.utc,
            ),
        }
        for product in products
    ]

    with pytest.raises(
        ValueError,
        match="No eligible products for order",
    ):
        generate_order_items(
            orders,
            future_products,
        )


def test_small_catalog_limits_distinct_item_count(
    orders,
    products,
):
    items = generate_order_items(
        orders,
        products[:1],
    )

    assert len(items) == len(orders)

    assert all(
        item["product_id"] == products[0]["product_id"]
        for item in items
    )


def test_same_seed_is_reproducible(orders, products):
    first = generate_order_items(
        orders, products, seed=42,
    )

    second = generate_order_items(
        orders, products, seed=42,
    )

    assert first == second


def test_different_seeds_change_results(
    orders,
    products,
):
    first = generate_order_items(
        orders, products, seed=42,
    )

    second = generate_order_items(
        orders, products, seed=43,
    )

    assert first != second


def test_input_order_does_not_change_results(
    orders,
    products,
):
    original = generate_order_items(
        orders,
        products,
    )

    reversed_result = generate_order_items(
        list(reversed(orders)),
        list(reversed(products)),
    )

    assert original == reversed_result


def test_prefix_stability(orders, products):
    small = generate_order_items(
        orders[:10],
        products,
    )

    large = generate_order_items(
        orders,
        products,
    )

    assert small == large[:len(small)]


def test_generator_does_not_modify_inputs(
    orders,
    products,
):
    original_orders = [
        order.copy()
        for order in orders
    ]

    original_products = [
        product.copy()
        for product in products
    ]

    generate_order_items(orders, products)

    assert orders == original_orders
    assert products == original_products


@pytest.mark.parametrize(
    "invalid_seed",
    [None, True, 42.0, "42"],
)
def test_reject_invalid_seed(
    orders,
    products,
    invalid_seed,
):
    with pytest.raises(TypeError, match="Seed"):
        generate_order_items(
            orders,
            products,
            seed=invalid_seed,
        )


def test_reject_non_list_orders(orders, products):
    with pytest.raises(TypeError, match="Orders"):
        generate_order_items(
            tuple(orders),
            products,
        )


def test_reject_non_list_products(orders, products):
    with pytest.raises(TypeError, match="Products"):
        generate_order_items(
            orders,
            tuple(products),
        )


def test_reject_empty_orders(products):
    with pytest.raises(
        ValueError,
        match="No order records",
    ):
        generate_order_items([], products)


def test_reject_empty_products(orders):
    with pytest.raises(
        ValueError,
        match="No product records",
    ):
        generate_order_items(orders, [])


def test_reject_duplicate_order_references(
    orders,
    products,
):
    with pytest.raises(
        ValueError,
        match="Duplicate order ID",
    ):
        generate_order_items(
            [orders[0], orders[0]],
            products,
        )


def test_reject_duplicate_product_references(
    orders,
    products,
):
    with pytest.raises(
        ValueError,
        match="Duplicate product ID",
    ):
        generate_order_items(
            orders,
            [products[0], products[0]],
        )


def test_product_popularity_distribution(products):
    ids = [
        product["product_id"]
        for product in products
    ]

    weights = build_product_weights(ids)

    assert set(weights) == set(ids)

    assert Counter(weights.values()) == {
        5: 2,
        2: 3,
        1: 5,
    }


def test_popularity_assignment_is_deterministic(
    products,
):
    ids = [
        product["product_id"]
        for product in products
    ]

    first = build_product_weights(ids, seed=42)

    second = build_product_weights(
        list(reversed(ids)),
        seed=42,
    )

    assert first == second


def test_weighted_selection_returns_distinct_positions():
    positions = select_distinct_products(
        cumulative_weights=[5, 7, 8],
        eligible_count=3,
        item_count=3,
        rng=random.Random(42),
    )

    assert len(positions) == 3
    assert set(positions) == {0, 1, 2}


def test_weighted_selection_respects_eligibility():
    positions = select_distinct_products(
        cumulative_weights=[5, 7, 8],
        eligible_count=2,
        item_count=2,
        rng=random.Random(42),
    )

    assert set(positions) == {0, 1}


@pytest.mark.parametrize("eligible_count", [0, 4])
def test_reject_invalid_eligible_count(eligible_count):
    with pytest.raises(
        ValueError,
        match="Invalid eligible product count",
    ):
        select_distinct_products(
            cumulative_weights=[5, 7, 8],
            eligible_count=eligible_count,
            item_count=1,
            rng=random.Random(42),
        )


@pytest.mark.parametrize("item_count", [0, 4])
def test_reject_invalid_selection_count(item_count):
    with pytest.raises(
        ValueError,
        match="Invalid requested item count",
    ):
        select_distinct_products(
            cumulative_weights=[5, 7, 8],
            eligible_count=3,
            item_count=item_count,
            rng=random.Random(42),
        )


def test_reject_item_identifier_capacity_overflow(
    orders,
    products,
    monkeypatch,
):
    monkeypatch.setattr(
        "generate_order_items.MAX_ORDER_ITEM_COUNT",
        1,
    )

    with pytest.raises(
        ValueError,
        match="Maximum order item population",
    ):
        generate_order_items(
            orders[:2],
            products[:1],
        )