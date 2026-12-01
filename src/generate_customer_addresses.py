
import csv
import random
from pathlib import Path
from collections import Counter


LOCATION_FILE = (
    Path(__file__).resolve().parent
    / "reference_data"
    / "malaysian_locations.csv"
)


def load_locations() -> list[dict[str, str]]:
    """Load Malaysian location reference data."""

    with LOCATION_FILE.open(
        encoding="utf-8",
        newline="",
    ) as file:
        locations = list(csv.DictReader(file))

    if len(locations) < 2:
        raise ValueError(
            "At least two reference locations are required."
        )

    return locations


def generate_customer_addresses(
    customer_ids: list[str],
    address_count: int,
    seed: int = 42,
) -> list[dict[str, str]]:
    """Generate repeatable synthetic customer addresses."""

    if not customer_ids:
        raise ValueError("Customer IDs cannot be empty.")

    if any(
        not isinstance(customer_id, str)
        or not customer_id.strip()
        for customer_id in customer_ids
    ):
        raise ValueError(
            "Customer IDs must be non-empty strings."
        )

    if len(customer_ids) != len(set(customer_ids)):
        raise ValueError("Customer IDs must be unique.")


    customer_count = len(customer_ids)

    # Validate the address count data type.
    if type(address_count) is not int:
        raise ValueError("Address count must be an integer.")

    # Validate the address count range.
    if not customer_count <= address_count <= customer_count * 2:
        raise ValueError(
            "Address count must allow one or two "
            "addresses per customer."
        )

    
    if type(address_count) is not int:
        raise ValueError("Address count must be an integer.")

    rng = random.Random(seed)
    locations = load_locations()

    addresses = []
    primary_locations = {}

    # Generate one address for every customer.
    for customer_id in customer_ids:
        location = rng.choice(locations)

        primary_locations[customer_id] = location

        addresses.append(
            {
                "address_id": f"ADDR{len(addresses) + 1:05d}",
                "customer_id": customer_id,
                **location,
            }
        )

    # Determine how many additional addresses are needed.
    extra_count = address_count - customer_count

    # Randomly determine which customers get a second address.
    shuffled_ids = customer_ids.copy()
    rng.shuffle(shuffled_ids)

    for customer_id in shuffled_ids[:extra_count]:
        available_locations = [
            location
            for location in locations
            if location != primary_locations[customer_id]
        ]

        location = rng.choice(available_locations)

        addresses.append(
            {
                "address_id": f"ADDR{len(addresses) + 1:05d}",
                "customer_id": customer_id,
                **location,
            }
        )

    validate_customer_addresses(
        addresses=addresses,
        customer_ids=customer_ids,
        address_count=address_count,
        locations=locations,
    )

    return addresses


def validate_customer_addresses(
    addresses: list[dict[str, str]],
    customer_ids: list[str],
    address_count: int,
    locations: list[dict[str, str]],
) -> None:
    """Validate generated customer address records."""

    if len(addresses) != address_count:
        raise ValueError("Unexpected number of addresses.")

    required_fields = {
        "address_id",
        "customer_id",
        "city",
        "state",
        "postcode",
    }

    valid_customer_ids = set(customer_ids)

    valid_locations = {
        (
            location["city"],
            location["state"],
            location["postcode"],
        )
        for location in locations
    }

    seen_address_ids = set()
    seen_customer_locations = set()
    addresses_per_customer = Counter()

    for address in addresses:

        # Validate required fields.
        if set(address) != required_fields:
            raise ValueError("Invalid address fields.")

        # Validate completeness.
        if any(
            not isinstance(value, str) or not value.strip()
            for value in address.values()
        ):
            raise ValueError("Address contains invalid or blank values.")

        address_id = address["address_id"]
        customer_id = address["customer_id"]
        postcode = address["postcode"]

        # Validate address ID uniqueness.
        if address_id in seen_address_ids:
            raise ValueError(f"Duplicate address ID: {address_id}")

        seen_address_ids.add(address_id)

        # Validate referential integrity.
        if customer_id not in valid_customer_ids:
            raise ValueError(f"Unknown customer ID: {customer_id}")

        # Validate Malaysian postcode format.
        if (
            len(postcode) != 5
            or not postcode.isascii()
            or not postcode.isdigit()
        ):
            raise ValueError(f"Invalid postcode: {postcode}")

        # Validate location consistency.
        location = (
            address["city"],
            address["state"],
            postcode,
        )

        if location not in valid_locations:
            raise ValueError(f"Invalid location: {location}")

        # Prevent repeated locations for the same customer.
        customer_location = (customer_id, *location)

        if customer_location in seen_customer_locations:
            raise ValueError(
                f"Duplicate location for customer: {customer_id}"
            )

        seen_customer_locations.add(customer_location)

        addresses_per_customer[customer_id] += 1

    # Validate customer coverage and address distribution.
    for customer_id in customer_ids:
        count = addresses_per_customer[customer_id]

        if not 1 <= count <= 2:
            raise ValueError(
                f"Customer {customer_id} has {count} addresses."
            )
