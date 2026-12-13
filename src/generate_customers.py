import random

from datetime import datetime, timedelta, timezone

from faker import Faker

from malaysian_names import MalaysianNameProvider


CUSTOMER_REGISTRATION_START = datetime(
    2024, 1, 1,
    tzinfo=timezone.utc,
)

CUSTOMER_REGISTRATION_END = datetime(
    2026, 11, 1,
    tzinfo=timezone.utc,
)

CUSTOMER_TIMESTAMP_SEED = 42


def generate_customers(count: int) -> list[dict]:

    if type(count) is not int:
        raise TypeError(
            "Customer count must be an integer."
        )

    if count < 0:
        raise ValueError(
            "Customer count cannot be negative."
        )

    fake = Faker("en_MS")

    fake.add_provider(MalaysianNameProvider)

    fake.seed_instance(42)

    timestamp_rng = random.Random(
        CUSTOMER_TIMESTAMP_SEED
    )

    registration_seconds = int(
        (
            CUSTOMER_REGISTRATION_END
            - CUSTOMER_REGISTRATION_START
        ).total_seconds()
    )

    customers = []

    for number in range(1, count + 1):

        customer_id = f"CUST{number:05d}"

        created_at = (
            CUSTOMER_REGISTRATION_START
            + timedelta(
                seconds=timestamp_rng.randrange(
                    registration_seconds
                )
            )
        )

        customer = {
            "customer_id": customer_id,
            "full_name": fake.malaysian_name(),
            "email": f"{customer_id.lower()}@example.com",
            "created_at": created_at,
        }

        customers.append(customer)

    return customers


if __name__ == "__main__":

    customers = generate_customers(5)

    for customer in customers:
        print(customer)