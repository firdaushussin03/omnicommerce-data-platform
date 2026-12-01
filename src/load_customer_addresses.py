
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Engine


FIELD_LENGTHS = {
    "address_id": 20,
    "customer_id": 20,
    "city": 100,
    "state": 100,
    "postcode": 10,
}


SELECT_EXISTING_ADDRESSES = text(
    """
    SELECT
        address_id,
        customer_id,
        city,
        state,
        postcode
    FROM customer_addresses
    WHERE address_id IN :address_ids
    """
).bindparams(
    bindparam("address_ids", expanding=True)
)


INSERT_ADDRESSES = text(
    """
    INSERT INTO customer_addresses (
        address_id,
        customer_id,
        city,
        state,
        postcode
    )
    VALUES (
        :address_id,
        :customer_id,
        :city,
        :state,
        :postcode
    )
    """
)


def validate_address_batch(
    addresses: list[dict],
) -> None:
    """Validate records before database loading."""

    if not isinstance(addresses, list):
        raise ValueError("Addresses must be a list.")

    seen_ids = set()

    for address in addresses:

        if not isinstance(address, dict):
            raise ValueError("Address must be a dictionary.")

        if set(address) != set(FIELD_LENGTHS):
            raise ValueError("Invalid address fields.")

        for field, max_length in FIELD_LENGTHS.items():
            value = address[field]

            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"Invalid value for {field}."
                )

            if len(value) > max_length:
                raise ValueError(
                    f"{field} exceeds maximum length "
                    f"of {max_length}."
                )

        address_id = address["address_id"]
        postcode = address["postcode"]

        if address_id in seen_ids:
            raise ValueError(
                f"Duplicate address ID: {address_id}"
            )

        seen_ids.add(address_id)

        if (
            len(postcode) != 5
            or not postcode.isascii()
            or not postcode.isdigit()
        ):
            raise ValueError(
                f"Invalid postcode: {postcode}"
            )


def load_customer_addresses(
    engine: Engine,
    addresses: list[dict],
    batch_size: int = 1000,
) -> dict[str, int]:
    """Load customer addresses transactionally and idempotently."""

    if type(batch_size) is not int or batch_size <= 0:
        raise ValueError(
            "Batch size must be a positive integer."
        )

    validate_address_batch(addresses)

    inserted = 0
    skipped = 0

    if not addresses:
        return {
            "inserted": inserted,
            "skipped": skipped,
        }

    with engine.begin() as connection:

        for start in range(0, len(addresses), batch_size):

            batch = addresses[start:start + batch_size]

            address_ids = [
                address["address_id"]
                for address in batch
            ]

            existing_rows = connection.execute(
                SELECT_EXISTING_ADDRESSES,
                {"address_ids": address_ids},
            ).mappings().all()

            existing_addresses = {
                row["address_id"]: dict(row)
                for row in existing_rows
            }

            new_addresses = []

            for address in batch:

                address_id = address["address_id"]

                existing = existing_addresses.get(
                    address_id
                )

                if existing is None:
                    new_addresses.append(address)

                elif existing == address:
                    skipped += 1

                else:
                    raise ValueError(
                        f"Conflicting data for address ID: "
                        f"{address_id}"
                    )

            if new_addresses:

                connection.execute(
                    INSERT_ADDRESSES,
                    new_addresses,
                )

                inserted += len(new_addresses)

    return {
        "inserted": inserted,
        "skipped": skipped,
    }
