import random

from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from generate_orders import (
    ORDER_SIMULATION_START,
    SIMULATION_CUTOFF,
    LAST_SIMULATION_TIMESTAMP,
    MAX_ORDER_COUNT,
    ORDER_STATUSES,
    STATUS_DELAYS,
    build_customer_index,
    build_customer_weights,
    get_status_weights,
    generate_order_state,
    generate_orders,
)


@pytest.fixture
def customers():

    # Customers register at different stages
    # of the simulated business timeline.
    return [
        {
            "customer_id": f"CUST{number:05d}",

            "created_at": (
                datetime(
                    2025, 1, 1,
                    tzinfo=timezone.utc,
                )
                if number % 2 == 0
                else datetime(
                    2026, 10, 15,
                    tzinfo=timezone.utc,
                )
            ),
        }

        for number in range(1, 101)
    ]


# 01. Generation argument validation.


@pytest.mark.parametrize(
    "count",
    [0, 1, 5, 100],
)
def test_generate_expected_order_count(
    customers,
    count,
):

    orders = generate_orders(
        customers,
        order_count=count,
    )

    assert len(orders) == count


@pytest.mark.parametrize(
    "invalid_count",
    [True, "5", 5.5, None],
)
def test_invalid_order_count_type(
    customers,
    invalid_count,
):

    with pytest.raises(
        TypeError,
        match="Order count must be an integer",
    ):

        generate_orders(
            customers,
            order_count=invalid_count,
        )


@pytest.mark.parametrize(
    "invalid_count",
    [-1, MAX_ORDER_COUNT + 1],
)
def test_invalid_order_count_range(
    customers,
    invalid_count,
):

    with pytest.raises(
        ValueError,
        match="Order count must be between",
    ):

        generate_orders(
            customers,
            order_count=invalid_count,
        )


@pytest.mark.parametrize(
    "invalid_seed",
    [True, "42", 1.5, None],
)
def test_invalid_seed(
    customers,
    invalid_seed,
):

    with pytest.raises(
        TypeError,
        match="Seed must be an integer",
    ):

        generate_orders(
            customers,
            order_count=10,
            seed=invalid_seed,
        )


# 02. Order structure and temporal consistency.


def test_order_fields_and_identifiers(customers):

    orders = generate_orders(
        customers,
        order_count=100,
    )

    expected_fields = {
        "order_id",
        "customer_id",
        "order_date",
        "order_status",
        "updated_at",
    }

    order_ids = set()

    for number, order in enumerate(
        orders,
        start=1,
    ):

        assert set(order) == expected_fields

        assert (
            order["order_id"]
            == f"ORD{number:06d}"
        )

        assert order["order_id"] not in order_ids

        order_ids.add(order["order_id"])


def test_order_temporal_consistency(customers):

    customer_index = build_customer_index(
        customers
    )

    orders = generate_orders(
        customers,
        order_count=1000,
    )

    for order in orders:

        customer_id = order["customer_id"]

        order_date = order["order_date"]

        updated_at = order["updated_at"]

        assert customer_id in customer_index

        assert (
            customer_index[customer_id]
            <= order_date
            <= updated_at
            < SIMULATION_CUTOFF
        )

        assert (
            ORDER_SIMULATION_START
            <= order_date
        )

        assert order_date.utcoffset() == timedelta(0)

        assert updated_at.utcoffset() == timedelta(0)

        assert order_date.microsecond == 0

        assert updated_at.microsecond == 0

        assert order["order_status"] in ORDER_STATUSES

        minimum_delay, maximum_delay = (
            STATUS_DELAYS[order["order_status"]]
        )

        actual_delay = (
            updated_at - order_date
        ).total_seconds()

        assert (
            minimum_delay
            <= actual_delay
            <= maximum_delay
        )


# 03. Reproducibility.


def test_order_generation_is_reproducible(
    customers,
):

    first = generate_orders(
        customers,
        order_count=100,
        seed=42,
    )

    second = generate_orders(
        customers,
        order_count=100,
        seed=42,
    )

    assert first == second


def test_different_seed_changes_orders(
    customers,
):

    first = generate_orders(
        customers,
        order_count=100,
        seed=42,
    )

    second = generate_orders(
        customers,
        order_count=100,
        seed=99,
    )

    assert first != second


def test_order_generation_is_prefix_stable(
    customers,
):

    small = generate_orders(
        customers,
        order_count=10,
    )

    large = generate_orders(
        customers,
        order_count=1000,
    )

    assert small == large[:10]


def test_customer_input_order_does_not_change_orders(
    customers,
):

    original = generate_orders(
        customers,
        order_count=100,
    )

    reversed_input = generate_orders(
        list(reversed(customers)),
        order_count=100,
    )

    assert original == reversed_input


def test_generator_does_not_modify_customers(
    customers,
):

    original_customers = deepcopy(customers)

    generate_orders(
        customers,
        order_count=100,
    )

    assert customers == original_customers


# 04. Customer purchasing behaviour.


def test_customer_segment_distribution(
    customers,
):

    customer_ids = [
        customer["customer_id"]
        for customer in customers
    ]

    weights = build_customer_weights(
        customer_ids
    )

    distribution = Counter(
        weights.values()
    )

    assert distribution == {
        0: 20,
        1: 65,
        4: 15,
    }


def test_customer_weights_are_reproducible(
    customers,
):

    customer_ids = [
        customer["customer_id"]
        for customer in customers
    ]

    first = build_customer_weights(
        customer_ids,
        seed=42,
    )

    second = build_customer_weights(
        list(reversed(customer_ids)),
        seed=42,
    )

    assert first == second


def test_weighted_customer_purchasing_behaviour(
    customers,
):

    customer_ids = [
        customer["customer_id"]
        for customer in customers
    ]

    weights = build_customer_weights(
        customer_ids,
        seed=42,
    )

    orders = generate_orders(
        customers,
        order_count=10000,
        seed=42,
    )

    purchase_counts = Counter(
        order["customer_id"]
        for order in orders
    )

    non_buyers = [
        customer_id
        for customer_id, weight in weights.items()
        if weight == 0
    ]

    regular_buyers = [
        customer_id
        for customer_id, weight in weights.items()
        if weight == 1
    ]

    frequent_buyers = [
        customer_id
        for customer_id, weight in weights.items()
        if weight == 4
    ]

    assert all(
        purchase_counts[customer_id] == 0
        for customer_id in non_buyers
    )

    regular_average = (
        sum(
            purchase_counts[customer_id]
            for customer_id in regular_buyers
        )
        / len(regular_buyers)
    )

    frequent_average = (
        sum(
            purchase_counts[customer_id]
            for customer_id in frequent_buyers
        )
        / len(frequent_buyers)
    )

    assert frequent_average > regular_average


# 05. Order status generation.


@pytest.mark.parametrize(
    "age_days,expected_weights",
    [
        (0, (30, 40, 20, 5, 5)),
        (2, (30, 40, 20, 5, 5)),
        (3, (5, 15, 35, 40, 5)),
        (7, (5, 15, 35, 40, 5)),
        (8, (0, 0, 2, 93, 5)),
        (100, (0, 0, 2, 93, 5)),
    ],
)
def test_order_status_weight_boundaries(
    age_days,
    expected_weights,
):

    assert (
        get_status_weights(age_days)
        == expected_weights
    )


def test_order_state_at_last_simulation_second():

    rng = random.Random(42)

    for _ in range(100):

        status, updated_at = generate_order_state(
            LAST_SIMULATION_TIMESTAMP,
            rng,
        )

        assert status in {
            "PENDING",
            "CANCELLED",
        }

        assert (
            updated_at
            == LAST_SIMULATION_TIMESTAMP
        )


def test_old_order_cannot_be_pending_or_confirmed():

    order_date = ORDER_SIMULATION_START

    rng = random.Random(42)

    for _ in range(100):

        status, updated_at = generate_order_state(
            order_date,
            rng,
        )

        assert status not in {
            "PENDING",
            "CONFIRMED",
        }

        assert (
            order_date
            <= updated_at
            < SIMULATION_CUTOFF
        )


# 06. Customer reference validation.


@pytest.mark.parametrize(
    "field,invalid_value",
    [
        ("customer_id", None),

        ("customer_id", "INVALID"),

        ("created_at", None),

        ("created_at", "2025-01-01"),

        (
            "created_at",
            datetime(2025, 1, 1),
        ),

        (
            "created_at",
            datetime(
                2025, 1, 1,
                tzinfo=timezone(
                    timedelta(hours=8)
                ),
            ),
        ),

        (
            "created_at",
            datetime(
                2025, 1, 1,
                microsecond=1,
                tzinfo=timezone.utc,
            ),
        ),

        (
            "created_at",
            datetime(
                2023, 12, 31,
                tzinfo=timezone.utc,
            ),
        ),

        (
            "created_at",
            datetime(
                2026, 11, 1,
                tzinfo=timezone.utc,
            ),
        ),
    ],
)
def test_invalid_customer_reference(
    customers,
    field,
    invalid_value,
):

    customers[0][field] = invalid_value

    with pytest.raises(ValueError):

        generate_orders(
            customers,
            order_count=10,
        )


def test_duplicate_customer_reference(
    customers,
):

    customers[1]["customer_id"] = (
        customers[0]["customer_id"]
    )

    with pytest.raises(
        ValueError,
        match="Duplicate customer ID",
    ):

        generate_orders(
            customers,
            order_count=10,
        )


def test_empty_customer_source():

    with pytest.raises(
        ValueError,
        match="No customer records available",
    ):

        generate_orders(
            [],
            order_count=10,
        )


def test_customer_source_must_be_list():

    with pytest.raises(
        TypeError,
        match="Customers must be a list",
    ):

        generate_orders(
            {},
            order_count=10,
        )


def test_invalid_customer_record_structure():

    with pytest.raises(
        ValueError,
        match="Record must be a dictionary",
    ):

        generate_orders(
            ["Invalid customer"],
            order_count=10,
        )


def test_customer_index_returns_expected_mapping(
    customers,
):

    expected = {
        customer["customer_id"]:
        customer["created_at"]

        for customer in customers
    }

    assert (
        build_customer_index(customers)
        == expected
    )


def test_generate_orders_with_one_customer(
    customers,
):

    single_customer = customers[:1]

    orders = generate_orders(
        single_customer,
        order_count=100,
    )

    assert len(orders) == 100

    assert all(
        order["customer_id"]
        == single_customer[0]["customer_id"]

        for order in orders
    )