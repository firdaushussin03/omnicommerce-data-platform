
from collections import Counter

import pytest

from src.generate_customer_addresses import (
    generate_customer_addresses,
    load_locations,
    validate_customer_addresses,
)


@pytest.fixture
def customer_ids():
    return [
        "CUST00001",
        "CUST00002",
        "CUST00003",
    ]


def test_load_locations():
    locations = load_locations()

    assert len(locations) >= 2

    for location in locations:
        assert set(location) == {
            "city",
            "state",
            "postcode",
        }

        assert location["city"].strip()
        assert location["state"].strip()
        assert len(location["postcode"]) == 5
        assert location["postcode"].isascii()
        assert location["postcode"].isdigit()


def test_postcode_preserves_leading_zero():
    locations = load_locations()

    assert any(
        location["postcode"] == "05000"
        for location in locations
    )


def test_generate_correct_address_count(customer_ids):
    addresses = generate_customer_addresses(
        customer_ids,
        address_count=5,
    )

    assert len(addresses) == 5


def test_address_ids_are_unique(customer_ids):
    addresses = generate_customer_addresses(
        customer_ids,
        address_count=5,
    )

    address_ids = [
        address["address_id"]
        for address in addresses
    ]

    assert len(address_ids) == len(set(address_ids))


def test_all_customers_have_addresses(customer_ids):
    addresses = generate_customer_addresses(
        customer_ids,
        address_count=5,
    )

    generated_customer_ids = {
        address["customer_id"]
        for address in addresses
    }

    assert generated_customer_ids == set(customer_ids)


def test_address_distribution(customer_ids):
    addresses = generate_customer_addresses(
        customer_ids,
        address_count=5,
    )

    counts = Counter(
        address["customer_id"]
        for address in addresses
    )

    assert sorted(counts.values()) == [1, 2, 2]


def test_reproducible_generation(customer_ids):
    first_result = generate_customer_addresses(
        customer_ids,
        address_count=5,
        seed=42,
    )

    second_result = generate_customer_addresses(
        customer_ids,
        address_count=5,
        seed=42,
    )

    assert first_result == second_result


@pytest.mark.parametrize("address_count", [3, 6])
def test_valid_address_count_boundaries(
    customer_ids,
    address_count,
):
    addresses = generate_customer_addresses(
        customer_ids,
        address_count=address_count,
    )

    assert len(addresses) == address_count


@pytest.mark.parametrize(
    "address_count",
    [0, 2, 7, -1, 5.5, "5", True],
)
def test_invalid_address_count(
    customer_ids,
    address_count,
):
    with pytest.raises(ValueError):
        generate_customer_addresses(
            customer_ids,
            address_count=address_count,
        )


@pytest.mark.parametrize(
    "invalid_ids",
    [
        [],
        [""],
        ["   "],
        [None],
        [123],
        ["CUST00001", "CUST00001"],
    ],
)
def test_invalid_customer_ids(invalid_ids):
    with pytest.raises(ValueError):
        generate_customer_addresses(
            invalid_ids,
            address_count=len(invalid_ids),
        )


@pytest.mark.parametrize(
    "field, invalid_value, error_message",
    [
        ("customer_id", "UNKNOWN", "Unknown customer ID"),
        ("city", "", "blank values"),
        ("state", "INVALID", "Invalid location"),
        ("postcode", "1234", "Invalid postcode"),
        ("postcode", "ABCDE", "Invalid postcode"),
        ("postcode", "99999", "Invalid location"),
    ],
)
def test_validation_rejects_invalid_records(
    customer_ids,
    field,
    invalid_value,
    error_message,
):
    addresses = generate_customer_addresses(
        customer_ids,
        address_count=5,
    )

    addresses[0][field] = invalid_value

    with pytest.raises(ValueError, match=error_message):
        validate_customer_addresses(
            addresses,
            customer_ids,
            address_count=5,
            locations=load_locations(),
        )


def test_validation_rejects_duplicate_address_ids(customer_ids):
    addresses = generate_customer_addresses(
        customer_ids,
        address_count=5,
    )

    addresses[1]["address_id"] = addresses[0]["address_id"]

    with pytest.raises(ValueError, match="Duplicate address ID"):
        validate_customer_addresses(
            addresses,
            customer_ids,
            address_count=5,
            locations=load_locations(),
        )


def test_full_scale_generation():
    customer_ids = [
        f"CUST{i:05d}"
        for i in range(1, 10001)
    ]

    addresses = generate_customer_addresses(
        customer_ids,
        address_count=12000,
        seed=42,
    )

    counts = Counter(
        address["customer_id"]
        for address in addresses
    )

    assert len(addresses) == 12000
    assert len(counts) == 10000

    assert len({
        address["address_id"]
        for address in addresses
    }) == 12000

    distribution = Counter(counts.values())

    assert distribution[1] == 8000
    assert distribution[2] == 2000
