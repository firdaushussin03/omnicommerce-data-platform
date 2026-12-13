import random
import re

from datetime import datetime, timedelta, timezone
from itertools import accumulate

from generate_customers import (
    CUSTOMER_REGISTRATION_START,
    CUSTOMER_REGISTRATION_END,
)


ORDER_SIMULATION_START = datetime(
    2026, 1, 1,
    tzinfo=timezone.utc,
)

SIMULATION_CUTOFF = datetime(
    2026, 12, 1,
    tzinfo=timezone.utc,
)

LAST_SIMULATION_TIMESTAMP = (
    SIMULATION_CUTOFF
    - timedelta(seconds=1)
)

MAX_ORDER_COUNT = 999_999

SECONDS_PER_DAY = 86_400


ORDER_STATUSES = (
    "PENDING",
    "CONFIRMED",
    "SHIPPED",
    "DELIVERED",
    "CANCELLED",
)


# Minimum and maximum update delays in seconds.
STATUS_DELAYS = {
    "PENDING": (0, 0),

    "CONFIRMED": (
        60,
        SECONDS_PER_DAY,
    ),

    "SHIPPED": (
        3600,
        7 * SECONDS_PER_DAY,
    ),

    "DELIVERED": (
        SECONDS_PER_DAY,
        14 * SECONDS_PER_DAY,
    ),

    "CANCELLED": (
        0,
        3 * SECONDS_PER_DAY,
    ),
}


def build_customer_index(
    customers: list[dict],
) -> dict[str, datetime]:

    if not isinstance(customers, list):
        raise TypeError(
            "Customers must be a list."
        )

    if not customers:
        raise ValueError(
            "No customer records available."
        )

    customer_index = {}

    for row_number, customer in enumerate(
        customers,
        start=1,
    ):

        if not isinstance(customer, dict):
            raise ValueError(
                f"Customer row {row_number}: "
                "Record must be a dictionary."
            )

        customer_id = customer.get("customer_id")

        created_at = customer.get("created_at")

        if (
            not isinstance(customer_id, str)
            or not re.fullmatch(
                r"CUST[0-9]{5,16}",
                customer_id,
            )
        ):
            raise ValueError(
                f"Customer row {row_number}: "
                "Invalid customer ID."
            )

        if customer_id in customer_index:
            raise ValueError(
                f"Duplicate customer ID: {customer_id}"
            )

        if not isinstance(created_at, datetime):
            raise ValueError(
                f"Customer {customer_id}: "
                "created_at must be a datetime."
            )

        if (
            created_at.tzinfo is None
            or created_at.utcoffset() != timedelta(0)
        ):
            raise ValueError(
                f"Customer {customer_id}: "
                "created_at must be timezone-aware UTC."
            )

        if created_at.microsecond != 0:
            raise ValueError(
                f"Customer {customer_id}: "
                "created_at must have whole-second precision."
            )

        if not (
            CUSTOMER_REGISTRATION_START
            <= created_at
            < CUSTOMER_REGISTRATION_END
        ):
            raise ValueError(
                f"Customer {customer_id}: "
                "created_at is outside the registration period."
            )

        customer_index[customer_id] = created_at

    return customer_index


def build_customer_weights(
    customer_ids: list[str],
    seed: int = 42,
) -> dict[str, int]:

    # Canonical ordering ensures the same customer
    # population produces the same segment assignments.
    shuffled_ids = sorted(customer_ids)

    segment_rng = random.Random(seed + 1)

    segment_rng.shuffle(shuffled_ids)

    customer_count = len(shuffled_ids)

    non_buyer_count = (
        customer_count * 20 // 100
    )

    frequent_buyer_count = (
        customer_count * 15 // 100
    )

    frequent_buyer_end = (
        non_buyer_count
        + frequent_buyer_count
    )

    weights = {}

    for position, customer_id in enumerate(
        shuffled_ids
    ):

        if position < non_buyer_count:

            weights[customer_id] = 0

        elif position < frequent_buyer_end:

            weights[customer_id] = 4

        else:

            weights[customer_id] = 1

    return weights


def get_status_weights(
    age_days: int,
) -> tuple[int, ...]:

    if age_days < 3:

        return (30, 40, 20, 5, 5)

    if age_days < 8:

        return (5, 15, 35, 40, 5)

    return (0, 0, 2, 93, 5)


def generate_order_state(
    order_date: datetime,
    rng: random.Random,
) -> tuple[str, datetime]:

    age_days = (
        SIMULATION_CUTOFF - order_date
    ).days

    available_seconds = int(
        (
            LAST_SIMULATION_TIMESTAMP
            - order_date
        ).total_seconds()
    )

    base_weights = get_status_weights(
        age_days
    )

    # Exclude statuses that cannot occur within
    # the remaining simulation time.
    eligible_weights = [
        weight
        if STATUS_DELAYS[status][0]
        <= available_seconds
        else 0

        for status, weight in zip(
            ORDER_STATUSES,
            base_weights,
        )
    ]

    order_status = rng.choices(
        ORDER_STATUSES,
        weights=eligible_weights,
        k=1,
    )[0]

    minimum_delay, maximum_delay = (
        STATUS_DELAYS[order_status]
    )

    maximum_delay = min(
        maximum_delay,
        available_seconds,
    )

    update_delay = rng.randint(
        minimum_delay,
        maximum_delay,
    )

    updated_at = (
        order_date
        + timedelta(seconds=update_delay)
    )

    return order_status, updated_at


def generate_orders(
    customers: list[dict],
    order_count: int,
    seed: int = 42,
) -> list[dict]:

    if type(order_count) is not int:
        raise TypeError(
            "Order count must be an integer."
        )

    if not 0 <= order_count <= MAX_ORDER_COUNT:
        raise ValueError(
            f"Order count must be between "
            f"0 and {MAX_ORDER_COUNT}."
        )

    if type(seed) is not int:
        raise TypeError(
            "Seed must be an integer."
        )

    customer_index = build_customer_index(
        customers
    )

    customer_ids = sorted(customer_index)

    customer_weights = build_customer_weights(
        customer_ids,
        seed=seed,
    )

    cumulative_weights = list(
        accumulate(
            customer_weights[customer_id]
            for customer_id in customer_ids
        )
    )

    rng = random.Random(seed)

    orders = []

    for number in range(1, order_count + 1):

        order_id = f"ORD{number:06d}"

        customer_id = rng.choices(
            customer_ids,
            cum_weights=cumulative_weights,
            k=1,
        )[0]

        customer_created_at = customer_index[
            customer_id
        ]

        earliest_order_date = max(
            ORDER_SIMULATION_START,
            customer_created_at,
        )

        available_seconds = int(
            (
                LAST_SIMULATION_TIMESTAMP
                - earliest_order_date
            ).total_seconds()
        )

        order_date = (
            earliest_order_date
            + timedelta(
                seconds=rng.randint(
                    0,
                    available_seconds,
                )
            )
        )

        order_status, updated_at = (
            generate_order_state(
                order_date,
                rng,
            )
        )

        order = {
            "order_id": order_id,
            "customer_id": customer_id,
            "order_date": order_date,
            "order_status": order_status,
            "updated_at": updated_at,
        }

        orders.append(order)

    return orders