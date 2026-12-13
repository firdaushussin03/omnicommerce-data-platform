import re

from datetime import datetime, timedelta

from generate_customers import (
    CUSTOMER_REGISTRATION_START,
    CUSTOMER_REGISTRATION_END,
    generate_customers,
)


FIELD_MAX_LENGTHS = {
    "customer_id": 20,
    "full_name": 150,
    "email": 255,
}


def validate_customers(
    customers: list[dict],
    expected_count: int,
) -> None:

    # Rule 1: Validate function arguments.
    if not isinstance(customers, list):
        raise TypeError("Customers must be a list.")

    if type(expected_count) is not int:
        raise TypeError(
            "Expected count must be an integer."
        )

    if expected_count < 0:
        raise ValueError(
            "Expected count cannot be negative."
        )

    # Rule 2: Validate record count.
    if len(customers) != expected_count:
        raise ValueError(
            f"Expected {expected_count} customers, "
            f"but received {len(customers)}."
        )

    customer_ids = {}
    emails = {}

    for row_number, customer in enumerate(
        customers,
        start=1,
    ):

        # Rule 3: Validate record structure.
        if not isinstance(customer, dict):
            raise ValueError(
                f"Customer row {row_number}: "
                "Record must be a dictionary."
            )

        # Rule 4: Validate required string fields.
        for field, max_length in FIELD_MAX_LENGTHS.items():

            if field not in customer:
                raise ValueError(
                    f"Customer row {row_number}: "
                    f"{field} is missing."
                )

            value = customer[field]

            if value is None:
                raise ValueError(
                    f"Customer row {row_number}: "
                    f"{field} cannot be NULL."
                )

            if not isinstance(value, str):
                raise ValueError(
                    f"Customer row {row_number}: "
                    f"{field} must be a string, "
                    f"received {type(value).__name__}."
                )

            if not value.strip():
                raise ValueError(
                    f"Customer row {row_number}: "
                    f"{field} cannot be empty."
                )

            if len(value) > max_length:
                raise ValueError(
                    f"Customer row {row_number}: "
                    f"{field} exceeds {max_length} characters."
                )

        customer_id = customer["customer_id"]
        email = customer["email"].casefold()

        # Rule 5: Validate customer ID format.
        if not re.fullmatch(
            r"CUST[0-9]{5,16}",
            customer_id,
        ):
            raise ValueError(
                f"Customer row {row_number}: "
                f"Invalid customer ID format: {customer_id}."
            )

        # Rule 6: Validate basic email format.
        if not re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+",
            email,
        ):
            raise ValueError(
                f"Customer row {row_number}: "
                "Invalid email format."
            )

        # Rule 7: Validate registration timestamp.
        if "created_at" not in customer:
            raise ValueError(
                f"Customer row {row_number}: "
                "created_at is missing."
            )

        created_at = customer["created_at"]

        if created_at is None:
            raise ValueError(
                f"Customer row {row_number}: "
                "created_at cannot be NULL."
            )

        if not isinstance(created_at, datetime):
            raise ValueError(
                f"Customer row {row_number}: "
                "created_at must be a datetime."
            )

        if (
            created_at.tzinfo is None
            or created_at.utcoffset() is None
        ):
            raise ValueError(
                f"Customer row {row_number}: "
                "created_at must be timezone-aware."
            )

        if created_at.utcoffset() != timedelta(0):
            raise ValueError(
                f"Customer row {row_number}: "
                "created_at must use UTC."
            )

        if created_at.microsecond != 0:
            raise ValueError(
                f"Customer row {row_number}: "
                "created_at must have whole-second precision."
            )

        if not (
            CUSTOMER_REGISTRATION_START
            <= created_at
            < CUSTOMER_REGISTRATION_END
        ):
            raise ValueError(
                f"Customer row {row_number}: "
                "created_at is outside the registration period."
            )

        # Rule 8: Check duplicate customer IDs.
        if customer_id in customer_ids:
            raise ValueError(
                f"Customer row {row_number}: "
                f"Duplicate customer ID: {customer_id}. "
                f"First appeared in row "
                f"{customer_ids[customer_id]}."
            )

        # Rule 9: Check duplicate emails.
        if email in emails:
            raise ValueError(
                f"Customer row {row_number}: "
                "Duplicate email. "
                f"First appeared in row {emails[email]}."
            )

        customer_ids[customer_id] = row_number
        emails[email] = row_number

    print(
        f"PASS: Validated {len(customers)} customers."
    )


if __name__ == "__main__":

    customers = generate_customers(5)

    validate_customers(
        customers,
        expected_count=5,
    )