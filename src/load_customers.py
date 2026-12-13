from sqlalchemy import bindparam, text
from sqlalchemy.engine import Engine

from validate_customers import validate_customers


def load_customers(
    engine: Engine,
    customers: list[dict],
    batch_size: int = 1000,
) -> dict[str, int]:

    if type(batch_size) is not int or batch_size <= 0:
        raise ValueError(
            "Batch size must be a positive integer."
        )

    validate_customers(
        customers=customers,
        expected_count=len(customers),
    )

    inserted = 0
    skipped = 0

    select_statement = text("""
        SELECT
            customer_id,
            full_name,
            email,
            created_at
        FROM customers
        WHERE customer_id IN :customer_ids
    """).bindparams(
        bindparam(
            "customer_ids",
            expanding=True,
        )
    )

    insert_statement = text("""
        INSERT INTO customers (
            customer_id,
            full_name,
            email,
            created_at
        )
        VALUES (
            :customer_id,
            :full_name,
            :email,
            :created_at
        )
    """)

    # Use one transaction for the entire load.
    with engine.begin() as connection:

        for start in range(
            0,
            len(customers),
            batch_size,
        ):

            batch = customers[
                start:start + batch_size
            ]

            customer_ids = [
                customer["customer_id"]
                for customer in batch
            ]

            result = connection.execute(
                select_statement,
                {"customer_ids": customer_ids},
            )

            existing_customers = {
                row["customer_id"]: row
                for row in result.mappings()
            }

            new_customers = []

            for customer in batch:

                customer_id = customer["customer_id"]

                # MySQL DATETIME does not store timezone
                # information. Values are validated as UTC
                # before removing the timezone metadata.
                created_at = customer[
                    "created_at"
                ].replace(tzinfo=None)

                existing = existing_customers.get(
                    customer_id
                )

                if existing is None:

                    new_customers.append({
                        "customer_id": customer_id,
                        "full_name": customer["full_name"],
                        "email": customer["email"],
                        "created_at": created_at,
                    })

                else:

                    if (
                        existing["full_name"]
                        != customer["full_name"]
                        or existing["email"]
                        != customer["email"]
                        or existing["created_at"]
                        != created_at
                    ):
                        raise ValueError(
                            "Conflicting customer data: "
                            f"{customer_id}"
                        )

                    skipped += 1

            if new_customers:

                connection.execute(
                    insert_statement,
                    new_customers,
                )

                inserted += len(new_customers)

    return {
        "inserted": inserted,
        "skipped": skipped,
    }