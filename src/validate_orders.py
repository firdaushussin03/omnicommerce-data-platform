import re

from datetime import datetime, timedelta

from generate_orders import (
    MAX_ORDER_COUNT,
    ORDER_SIMULATION_START,
    SIMULATION_CUTOFF,
    ORDER_STATUSES,
    STATUS_DELAYS,
    build_customer_index,
    get_status_weights,
)


ORDER_FIELDS = (
    "order_id",
    "customer_id",
    "order_date",
    "order_status",
    "updated_at",
)


def _validate_timestamp(
    value,
    field: str,
    row_number: int,
) -> None:

    if not isinstance(value, datetime):
        raise ValueError(
            f"Order row {row_number}: "
            f"{field} must be a datetime."
        )

    if (
        value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(
            f"Order row {row_number}: "
            f"{field} must be timezone-aware."
        )

    if value.utcoffset() != timedelta(0):
        raise ValueError(
            f"Order row {row_number}: "
            f"{field} must use UTC."
        )

    if value.microsecond != 0:
        raise ValueError(
            f"Order row {row_number}: "
            f"{field} must have whole-second precision."
        )


def validate_orders(
    orders: list[dict],
    customers: list[dict],
    expected_count: int,
) -> None:

    # Rule 1: Validate function arguments.
    if not isinstance(orders, list):
        raise TypeError(
            "Orders must be a list."
        )

    if type(expected_count) is not int:
        raise TypeError(
            "Expected count must be an integer."
        )

    if not 0 <= expected_count <= MAX_ORDER_COUNT:
        raise ValueError(
            "Expected count must be between "
            f"0 and {MAX_ORDER_COUNT}."
        )

    # Rule 2: Validate record count.
    if len(orders) != expected_count:
        raise ValueError(
            f"Expected {expected_count} orders, "
            f"but received {len(orders)}."
        )

    # Validate and index the customer references.
    customer_index = build_customer_index(
        customers
    )

    seen_order_ids = {}

    for row_number, order in enumerate(
        orders,
        start=1,
    ):

        prefix = f"Order row {row_number}: "

        # Rule 3: Validate record structure.
        if not isinstance(order, dict):
            raise ValueError(
                prefix + "Record must be a dictionary."
            )

        # Rules 4 and 5: Required fields and NULL values.
        for field in ORDER_FIELDS:

            if field not in order:
                raise ValueError(
                    prefix + f"{field} is missing."
                )

            if order[field] is None:
                raise ValueError(
                    prefix + f"{field} cannot be NULL."
                )

        if set(order) != set(ORDER_FIELDS):
            raise ValueError(
                prefix + "Unexpected order fields."
            )

        order_id = order["order_id"]

        customer_id = order["customer_id"]

        order_status = order["order_status"]

        order_date = order["order_date"]

        updated_at = order["updated_at"]

        # Rule 6: Validate order ID format.
        if (
            not isinstance(order_id, str)
            or not re.fullmatch(
                r"ORD[0-9]{6}",
                order_id,
            )
            or order_id == "ORD000000"
        ):
            raise ValueError(
                prefix + "Invalid order ID."
            )

        # Rule 7: Detect duplicate order IDs.
        if order_id in seen_order_ids:
            raise ValueError(
                prefix
                + f"Duplicate order ID: {order_id}. "
                + "First appeared in row "
                + f"{seen_order_ids[order_id]}."
            )

        # Rule 8: Validate customer ID format.
        if (
            not isinstance(customer_id, str)
            or not re.fullmatch(
                r"CUST[0-9]{5,16}",
                customer_id,
            )
        ):
            raise ValueError(
                prefix + "Invalid customer ID."
            )

        # Rule 9: Validate customer reference.
        if customer_id not in customer_index:
            raise ValueError(
                prefix
                + f"Unknown customer ID: {customer_id}."
            )

        # Rule 10: Validate order status.
        if (
            not isinstance(order_status, str)
            or order_status not in ORDER_STATUSES
        ):
            raise ValueError(
                prefix + "Invalid order status."
            )

        # Rules 11–13: Validate timestamp representation.
        _validate_timestamp(
            order_date,
            "order_date",
            row_number,
        )

        _validate_timestamp(
            updated_at,
            "updated_at",
            row_number,
        )

        # Rule 14: Validate order simulation period.
        if not (
            ORDER_SIMULATION_START
            <= order_date
            < SIMULATION_CUTOFF
        ):
            raise ValueError(
                prefix
                + "order_date is outside the simulation period."
            )

        # Rule 15: Validate customer registration chronology.
        customer_created_at = customer_index[
            customer_id
        ]

        if order_date < customer_created_at:
            raise ValueError(
                prefix
                + "Order occurs before customer registration."
            )

        # Rule 16: Validate update chronology.
        if updated_at < order_date:
            raise ValueError(
                prefix
                + "updated_at cannot precede order_date."
            )

        # Rule 17: Validate update cutoff.
        if updated_at >= SIMULATION_CUTOFF:
            raise ValueError(
                prefix
                + "updated_at must precede the simulation cutoff."
            )

        # Rule 18: Validate status eligibility.
        age_days = (
            SIMULATION_CUTOFF - order_date
        ).days

        status_weights = get_status_weights(
            age_days
        )

        status_position = ORDER_STATUSES.index(
            order_status
        )

        if status_weights[status_position] == 0:
            raise ValueError(
                prefix
                + "Order status is not eligible "
                + "for the order age."
            )

        # Rule 19: Validate status-specific update delay.
        minimum_delay, maximum_delay = (
            STATUS_DELAYS[order_status]
        )

        actual_delay = (
            updated_at - order_date
        ).total_seconds()

        if not (
            minimum_delay
            <= actual_delay
            <= maximum_delay
        ):
            raise ValueError(
                prefix
                + "Update delay is invalid for "
                + f"status {order_status}."
            )

        seen_order_ids[order_id] = row_number

    print(
        f"PASS: Validated {len(orders):,} orders."
    )