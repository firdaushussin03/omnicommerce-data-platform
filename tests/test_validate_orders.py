from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from generate_orders import (
    MAX_ORDER_COUNT,
    ORDER_SIMULATION_START,
    SIMULATION_CUTOFF,
    LAST_SIMULATION_TIMESTAMP,
)

from validate_orders import (
    ORDER_FIELDS,
    validate_orders,
)


@pytest.fixture
def customers():

    return [
        {
            "customer_id": "CUST00001",
            "created_at": datetime(
                2025, 1, 1,
                tzinfo=timezone.utc,
            ),
        },
        {
            "customer_id": "CUST00002",
            "created_at": datetime(
                2026, 10, 15,
                tzinfo=timezone.utc,
            ),
        },
    ]


@pytest.fixture
def valid_orders():

    return [
        {
            "order_id": "ORD000001",
            "customer_id": "CUST00001",
            "order_date": datetime(
                2026, 6, 1,
                tzinfo=timezone.utc,
            ),
            "order_status": "DELIVERED",
            "updated_at": datetime(
                2026, 6, 4,
                tzinfo=timezone.utc,
            ),
        },
        {
            "order_id": "ORD000002",
            "customer_id": "CUST00002",
            "order_date": datetime(
                2026, 11, 30, 12,
                tzinfo=timezone.utc,
            ),
            "order_status": "PENDING",
            "updated_at": datetime(
                2026, 11, 30, 12,
                tzinfo=timezone.utc,
            ),
        },
    ]


# 01. Positive validation.


def test_valid_orders(valid_orders, customers):

    original_orders = deepcopy(valid_orders)

    original_customers = deepcopy(customers)

    assert validate_orders(
        orders=valid_orders,
        customers=customers,
        expected_count=2,
    ) is None

    assert valid_orders == original_orders

    assert customers == original_customers


def test_empty_order_batch(customers):

    assert validate_orders(
        orders=[],
        customers=customers,
        expected_count=0,
    ) is None


# 02. Function arguments and record count.


def test_orders_must_be_list(customers):

    with pytest.raises(
        TypeError,
        match="Orders must be a list",
    ):
        validate_orders(
            {},
            customers,
            expected_count=0,
        )


@pytest.mark.parametrize(
    "invalid_count",
    [True, "2", 2.5, None],
)
def test_invalid_expected_count_type(
    valid_orders,
    customers,
    invalid_count,
):

    with pytest.raises(
        TypeError,
        match="Expected count must be an integer",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=invalid_count,
        )


@pytest.mark.parametrize(
    "invalid_count",
    [-1, MAX_ORDER_COUNT + 1],
)
def test_invalid_expected_count_range(
    valid_orders,
    customers,
    invalid_count,
):

    with pytest.raises(
        ValueError,
        match="Expected count must be between",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=invalid_count,
        )


def test_incorrect_order_count(
    valid_orders,
    customers,
):

    with pytest.raises(
        ValueError,
        match="Expected 3 orders, but received 2",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=3,
        )


# 03. Record structure and required fields.


def test_invalid_order_structure(
    valid_orders,
    customers,
):

    valid_orders[0] = "Invalid record"

    with pytest.raises(
        ValueError,
        match="Record must be a dictionary",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


@pytest.mark.parametrize("field", ORDER_FIELDS)
def test_missing_order_field(
    valid_orders,
    customers,
    field,
):

    del valid_orders[0][field]

    with pytest.raises(
        ValueError,
        match=f"{field} is missing",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


@pytest.mark.parametrize("field", ORDER_FIELDS)
def test_null_order_field(
    valid_orders,
    customers,
    field,
):

    valid_orders[0][field] = None

    with pytest.raises(
        ValueError,
        match=f"{field} cannot be NULL",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


def test_unexpected_order_field(
    valid_orders,
    customers,
):

    valid_orders[0]["order_amount"] = 100

    with pytest.raises(
        ValueError,
        match="Unexpected order fields",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


# 04. Order identifiers.


@pytest.mark.parametrize(
    "invalid_id",
    [
        "",
        "ORD123",
        "ord000001",
        "ORD000000",
        123456,
    ],
)
def test_invalid_order_id(
    valid_orders,
    customers,
    invalid_id,
):

    valid_orders[0]["order_id"] = invalid_id

    with pytest.raises(
        ValueError,
        match="Invalid order ID",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


def test_duplicate_order_id(
    valid_orders,
    customers,
):

    valid_orders[1]["order_id"] = (
        valid_orders[0]["order_id"]
    )

    with pytest.raises(ValueError) as exc_info:

        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )

    assert str(exc_info.value) == (
        "Order row 2: Duplicate order ID: ORD000001. "
        "First appeared in row 1."
    )


# 05. Customer references.


@pytest.mark.parametrize(
    "invalid_id",
    ["", "CUST123", "cust00001", 12345],
)
def test_invalid_customer_id(
    valid_orders,
    customers,
    invalid_id,
):

    valid_orders[0]["customer_id"] = invalid_id

    with pytest.raises(
        ValueError,
        match="Invalid customer ID",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


def test_unknown_customer_reference(
    valid_orders,
    customers,
):

    valid_orders[0]["customer_id"] = "CUST99999"

    with pytest.raises(
        ValueError,
        match="Unknown customer ID: CUST99999",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


# 06. Order statuses.


@pytest.mark.parametrize(
    "invalid_status",
    ["UNKNOWN", "delivered", "", 123],
)
def test_invalid_order_status(
    valid_orders,
    customers,
    invalid_status,
):

    valid_orders[0]["order_status"] = invalid_status

    with pytest.raises(
        ValueError,
        match="Invalid order status",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


# 07. Timestamp representation.


@pytest.mark.parametrize(
    "field",
    ["order_date", "updated_at"],
)
@pytest.mark.parametrize(
    "invalid_timestamp,error_message",
    [
        (
            "2026-06-01",
            "must be a datetime",
        ),
        (
            datetime(2026, 6, 1),
            "must be timezone-aware",
        ),
        (
            datetime(
                2026, 6, 1,
                tzinfo=timezone(
                    timedelta(hours=8)
                ),
            ),
            "must use UTC",
        ),
        (
            datetime(
                2026, 6, 1,
                microsecond=123456,
                tzinfo=timezone.utc,
            ),
            "must have whole-second precision",
        ),
    ],
)
def test_invalid_order_timestamp(
    valid_orders,
    customers,
    field,
    invalid_timestamp,
    error_message,
):

    valid_orders[0][field] = invalid_timestamp

    with pytest.raises(
        ValueError,
        match=f"{field} {error_message}",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


# 08. Temporal consistency.


@pytest.mark.parametrize(
    "invalid_date",
    [
        ORDER_SIMULATION_START
        - timedelta(seconds=1),

        SIMULATION_CUTOFF,
    ],
)
def test_order_date_outside_simulation_period(
    valid_orders,
    customers,
    invalid_date,
):

    valid_orders[0]["order_date"] = invalid_date

    with pytest.raises(
        ValueError,
        match="order_date is outside the simulation period",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


def test_order_before_customer_registration(
    valid_orders,
    customers,
):

    valid_orders[1]["order_date"] = datetime(
        2026, 10, 14,
        tzinfo=timezone.utc,
    )

    with pytest.raises(
        ValueError,
        match="Order occurs before customer registration",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


def test_updated_at_before_order_date(
    valid_orders,
    customers,
):

    valid_orders[0]["updated_at"] = (
        valid_orders[0]["order_date"]
        - timedelta(seconds=1)
    )

    with pytest.raises(
        ValueError,
        match="updated_at cannot precede order_date",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


def test_updated_at_reaches_simulation_cutoff(
    valid_orders,
    customers,
):

    valid_orders[1]["updated_at"] = (
        SIMULATION_CUTOFF
    )

    with pytest.raises(
        ValueError,
        match="updated_at must precede the simulation cutoff",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


# 09. Status eligibility and update delays.


@pytest.mark.parametrize(
    "status",
    ["PENDING", "CONFIRMED"],
)
def test_old_order_status_is_ineligible(
    valid_orders,
    customers,
    status,
):

    valid_orders[0]["order_status"] = status

    with pytest.raises(
        ValueError,
        match="Order status is not eligible",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


@pytest.mark.parametrize(
    "row_index,status,delay_seconds",
    [
        (0, "DELIVERED", 86399),

        (0, "DELIVERED", 1209601),

        (1, "PENDING", 1),

        (1, "CONFIRMED", 59),
    ],
)
def test_invalid_status_update_delay(
    valid_orders,
    customers,
    row_index,
    status,
    delay_seconds,
):

    order = valid_orders[row_index]

    order["order_status"] = status

    order["updated_at"] = (
        order["order_date"]
        + timedelta(seconds=delay_seconds)
    )

    with pytest.raises(
        ValueError,
        match="Update delay is invalid",
    ):
        validate_orders(
            valid_orders,
            customers,
            expected_count=2,
        )


@pytest.mark.parametrize(
    "status,delay_seconds",
    [
        ("PENDING", 0),
        ("CONFIRMED", 60),
        ("SHIPPED", 3600),
        ("DELIVERED", 86400),
        ("CANCELLED", 0),
    ],
)
def test_valid_order_status_and_minimum_delay(
    valid_orders,
    customers,
    status,
    delay_seconds,
):

    order = valid_orders[1]

    order["order_date"] = datetime(
        2026, 11, 25,
        tzinfo=timezone.utc,
    )

    order["order_status"] = status

    order["updated_at"] = (
        order["order_date"]
        + timedelta(seconds=delay_seconds)
    )

    assert validate_orders(
        valid_orders,
        customers,
        expected_count=2,
    ) is None


# 10. Valid simulation boundaries.


@pytest.mark.parametrize(
    "timestamp",
    [
        ORDER_SIMULATION_START,
        LAST_SIMULATION_TIMESTAMP,
    ],
)
def test_valid_simulation_boundaries(
    customers,
    timestamp,
):

    orders = [
        {
            "order_id": "ORD000001",
            "customer_id": "CUST00001",
            "order_date": timestamp,
            "order_status": "CANCELLED",
            "updated_at": timestamp,
        }
    ]

    assert validate_orders(
        orders,
        customers,
        expected_count=1,
    ) is None


# 11. Invalid reference dataset.


def test_invalid_customer_source(
    valid_orders,
):

    with pytest.raises(
        ValueError,
        match="No customer records available",
    ):
        validate_orders(
            valid_orders,
            [],
            expected_count=2,
        )