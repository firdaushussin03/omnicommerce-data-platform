import re

from collections.abc import Iterable, Mapping
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.engine import Engine

from generate_customers import (
    CUSTOMER_REGISTRATION_START,
    CUSTOMER_REGISTRATION_END,
)


def normalize_customer_references(
    rows: Iterable[Mapping],
) -> list[dict]:

    customers = []

    seen_ids = set()

    for row_number, row in enumerate(
        rows,
        start=1,
    ):

        customer_id = row.get("customer_id")

        created_at = row.get("created_at")

        # Validate the customer identifier.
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

        # Detect duplicate customer identifiers.
        if customer_id in seen_ids:

            raise ValueError(
                f"Duplicate customer ID: {customer_id}"
            )

        # MySQL DATETIME should return a
        # timezone-naive Python datetime.
        if not isinstance(created_at, datetime):

            raise ValueError(
                f"Customer {customer_id}: "
                "created_at must be a datetime."
            )

        if created_at.tzinfo is not None:

            raise ValueError(
                f"Customer {customer_id}: "
                "Expected a timezone-naive MySQL datetime."
            )

        if created_at.microsecond != 0:

            raise ValueError(
                f"Customer {customer_id}: "
                "Expected whole-second precision."
            )

        # Restore the established UTC convention.
        created_at_utc = created_at.replace(
            tzinfo=timezone.utc
        )

        # Validate the historical registration period.
        if not (
            CUSTOMER_REGISTRATION_START
            <= created_at_utc
            < CUSTOMER_REGISTRATION_END
        ):

            raise ValueError(
                f"Customer {customer_id}: "
                "created_at is outside the registration period."
            )

        customers.append({
            "customer_id": customer_id,
            "created_at": created_at_utc,
        })

        seen_ids.add(customer_id)

    if not customers:

        raise ValueError(
            "No customer records available."
        )

    return customers


def extract_customers(
    engine: Engine,
) -> list[dict]:

    if engine.dialect.name != "mysql":

        raise ValueError(
            "Customer extraction requires a MySQL engine."
        )

    statement = text("""
        SELECT
            customer_id,
            created_at
        FROM customers
        ORDER BY customer_id
    """)

    with engine.connect() as connection:

        # Explicitly start a read-only transaction.
        connection.exec_driver_sql(
            "START TRANSACTION READ ONLY"
        )

        result = connection.execute(
            statement
        )

        customers = normalize_customer_references(
            result.mappings()
        )

    return customers