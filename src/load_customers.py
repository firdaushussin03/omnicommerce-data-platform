from sqlalchemy import bindparam, text
from sqlalchemy.engine import Engine


def load_customers(
    engine: Engine,
    customers: list[dict],
    batch_size: int = 1000,
) -> dict[str, int]:

    if type(batch_size) is not int or batch_size <= 0:
        raise ValueError(
            "Batch size must be a positive integer."
        )

    inserted = 0
    skipped = 0

    select_statement = text("""
        SELECT
            customer_id,
            full_name,
            email
        FROM customers
        WHERE customer_id IN :customer_ids
    """).bindparams(
        bindparam("customer_ids", expanding=True)
    )

    insert_statement = text("""
        INSERT INTO customers (
            customer_id,
            full_name,
            email
        )
        VALUES (
            :customer_id,
            :full_name,
            :email
        )
    """)

    # Begin a single transaction for the complete load.
    with engine.begin() as connection:

        for start in range(0, len(customers), batch_size):

            batch = customers[start:start + batch_size]

            customer_ids = [
                customer["customer_id"]
                for customer in batch
            ]

            # Retrieve existing customers in this batch.
            result = connection.execute(
                select_statement,
                {"customer_ids": customer_ids}
            )

            existing_customers = {
                row["customer_id"]: row
                for row in result.mappings()
            }

            new_customers = []

            for customer in batch:

                customer_id = customer["customer_id"]

                existing = existing_customers.get(customer_id)

                if existing is None:

                    new_customers.append({
                        "customer_id": customer_id,
                        "full_name": customer["full_name"],
                        "email": customer["email"],
                    })

                else:

                    # Detect conflicting existing records.
                    if (
                        existing["full_name"] != customer["full_name"]
                        or existing["email"] != customer["email"]
                    ):
                        raise ValueError(
                            f"Conflicting customer data: {customer_id}"
                        )

                    skipped += 1

            # Insert only customers that do not already exist.
            if new_customers:

                connection.execute(
                    insert_statement,
                    new_customers
                )

                inserted += len(new_customers)

    return {
        "inserted": inserted,
        "skipped": skipped,
    }