from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection, Engine

from validate_orders import validate_orders


SELECT_ORDERS = text("""
    SELECT
        order_id,
        customer_id,
        order_date,
        order_status,
        updated_at
    FROM public.orders
    WHERE order_id IN :order_ids
""").bindparams(
    bindparam(
        "order_ids",
        expanding=True,
    )
)


INSERT_ORDERS = text("""
    INSERT INTO public.orders (
        order_id,
        customer_id,
        order_date,
        order_status,
        updated_at
    )
    VALUES (
        :order_id,
        :customer_id,
        :order_date,
        :order_status,
        :updated_at
    )
""")


def _fetch_orders(
    connection: Connection,
    order_ids: list[str],
) -> dict[str, dict]:

    result = connection.execute(
        SELECT_ORDERS,
        {"order_ids": order_ids},
    )

    return {
        row["order_id"]: dict(row)
        for row in result.mappings()
    }


def load_orders(
    engine: Engine,
    orders: list[dict],
    customers: list[dict],
    batch_size: int = 1000,
) -> dict[str, int]:

    # Validate loader arguments.
    if type(batch_size) is not int or batch_size <= 0:

        raise ValueError(
            "Batch size must be a positive integer."
        )

    if engine.dialect.name != "postgresql":

        raise ValueError(
            "Order loading requires a PostgreSQL engine."
        )

    if not isinstance(orders, list):

        raise TypeError(
            "Orders must be a list."
        )

    # Validate the complete incoming dataset
    # before opening the write transaction.
    validate_orders(
        orders=orders,
        customers=customers,
        expected_count=len(orders),
    )

    inserted = 0
    skipped = 0

    # One transaction for the complete load.
    with engine.begin() as connection:

        for start in range(
            0,
            len(orders),
            batch_size,
        ):

            batch = orders[
                start:start + batch_size
            ]

            order_ids = [
                order["order_id"]
                for order in batch
            ]

            # Retrieve existing orders for this batch.
            existing_orders = _fetch_orders(
                connection,
                order_ids,
            )

            new_orders = []

            for order in batch:

                order_id = order["order_id"]

                existing = existing_orders.get(
                    order_id
                )

                if existing is None:

                    new_orders.append(order)

                else:

                    # Compare all five order fields.
                    if existing != order:

                        raise ValueError(
                            f"Conflicting order data: "
                            f"{order_id}"
                        )

                    skipped += 1

            # Insert only genuinely new orders.
            if new_orders:

                connection.execute(
                    INSERT_ORDERS,
                    new_orders,
                )

                inserted += len(new_orders)

            # Verify all records in the current batch.
            stored_orders = _fetch_orders(
                connection,
                order_ids,
            )

            expected_orders = {
                order["order_id"]: order
                for order in batch
            }

            if stored_orders != expected_orders:

                raise RuntimeError(
                    "Order batch reconciliation failed "
                    f"at offset {start}."
                )

        # Commit occurs only after every batch
        # has passed its reconciliation checks.

    return {
        "inserted": inserted,
        "skipped": skipped,
    }