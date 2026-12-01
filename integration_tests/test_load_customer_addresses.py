
import os
import subprocess
import sys

from pathlib import Path

import pytest

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from generate_customers import generate_customers
from load_customers import load_customers
from load_customer_addresses import (
    load_customer_addresses,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def seeded_addresses(clean_engine):
    """Prepare customers and sample address records."""

    customers = generate_customers(3)

    load_customers(
        engine=clean_engine,
        customers=customers,
    )

    return [
        {
            "address_id": "ADDR00001",
            "customer_id": customers[0]["customer_id"],
            "city": "Alor Setar",
            "state": "Kedah",
            "postcode": "05000",
        },
        {
            "address_id": "ADDR00002",
            "customer_id": customers[0]["customer_id"],
            "city": "Ipoh",
            "state": "Perak",
            "postcode": "30000",
        },
        {
            "address_id": "ADDR00003",
            "customer_id": customers[1]["customer_id"],
            "city": "Shah Alam",
            "state": "Selangor",
            "postcode": "40000",
        },
    ]


def fetch_addresses(engine):
    """Retrieve stored addresses in deterministic order."""

    with engine.connect() as connection:

        result = connection.execute(
            text(
                """
                SELECT
                    address_id,
                    customer_id,
                    city,
                    state,
                    postcode
                FROM customer_addresses
                ORDER BY address_id
                """
            )
        )

        return [
            dict(row)
            for row in result.mappings()
        ]


def test_insert_new_addresses(
    clean_engine,
    seeded_addresses,
):
    result = load_customer_addresses(
        clean_engine,
        seeded_addresses,
    )

    assert result == {
        "inserted": 3,
        "skipped": 0,
    }

    stored_addresses = fetch_addresses(clean_engine)

    assert stored_addresses == seeded_addresses

    # Leading-zero postcode must be preserved.
    assert stored_addresses[0]["postcode"] == "05000"

    # One customer can have multiple addresses.
    assert (
        stored_addresses[0]["customer_id"]
        == stored_addresses[1]["customer_id"]
    )


def test_identical_address_load_is_idempotent(
    clean_engine,
    seeded_addresses,
):
    first_result = load_customer_addresses(
        clean_engine,
        seeded_addresses,
    )

    before = fetch_addresses(clean_engine)

    second_result = load_customer_addresses(
        clean_engine,
        seeded_addresses,
    )

    after = fetch_addresses(clean_engine)

    assert first_result == {
        "inserted": 3,
        "skipped": 0,
    }

    assert second_result == {
        "inserted": 0,
        "skipped": 3,
    }

    assert before == after


def test_insert_only_missing_addresses(
    clean_engine,
    seeded_addresses,
):
    load_customer_addresses(
        clean_engine,
        seeded_addresses[:2],
    )

    result = load_customer_addresses(
        clean_engine,
        seeded_addresses,
    )

    assert result == {
        "inserted": 1,
        "skipped": 2,
    }

    assert (
        fetch_addresses(clean_engine)
        == seeded_addresses
    )


def test_conflicting_address_is_rejected(
    clean_engine,
    seeded_addresses,
):
    load_customer_addresses(
        clean_engine,
        seeded_addresses,
    )

    before = fetch_addresses(clean_engine)

    conflicting_address = {
        **seeded_addresses[0],
        "city": "Seremban",
        "state": "Negeri Sembilan",
        "postcode": "70000",
    }

    with pytest.raises(
        ValueError,
        match="Conflicting data for address ID",
    ):
        load_customer_addresses(
            clean_engine,
            [conflicting_address],
        )

    assert fetch_addresses(clean_engine) == before


def test_nonexistent_customer_is_rejected(
    clean_engine,
    seeded_addresses,
):
    invalid_address = {
        **seeded_addresses[0],
        "customer_id": "CUST99999",
    }

    with pytest.raises(IntegrityError) as error:
        load_customer_addresses(
            clean_engine,
            [invalid_address],
        )

    # MySQL error 1452: foreign key violation.
    assert error.value.orig.errno == 1452

    assert fetch_addresses(clean_engine) == []


def test_rollback_when_later_batch_has_invalid_customer(
    clean_engine,
    seeded_addresses,
):
    addresses = [
        seeded_addresses[0],
        seeded_addresses[1],
        {
            **seeded_addresses[2],
            "customer_id": "CUST99999",
        },
    ]

    with pytest.raises(IntegrityError) as error:
        load_customer_addresses(
            clean_engine,
            addresses,
            batch_size=2,
        )

    assert error.value.orig.errno == 1452

    # Earlier successful batch must also be rolled back.
    assert fetch_addresses(clean_engine) == []


def test_rollback_when_later_batch_has_conflict(
    clean_engine,
    seeded_addresses,
):
    load_customer_addresses(
        clean_engine,
        [seeded_addresses[2]],
    )

    before = fetch_addresses(clean_engine)

    conflicting_address = {
        **seeded_addresses[2],
        "city": "Kuantan",
        "state": "Pahang",
        "postcode": "25000",
    }

    addresses = [
        seeded_addresses[0],
        seeded_addresses[1],
        conflicting_address,
    ]

    with pytest.raises(
        ValueError,
        match="Conflicting data for address ID",
    ):
        load_customer_addresses(
            clean_engine,
            addresses,
            batch_size=2,
        )

    # Preserve existing data and roll back new records.
    assert fetch_addresses(clean_engine) == before


def test_duplicate_address_ids_are_rejected(
    clean_engine,
    seeded_addresses,
):
    addresses = [
        seeded_addresses[0],
        seeded_addresses[0].copy(),
    ]

    with pytest.raises(
        ValueError,
        match="Duplicate address ID",
    ):
        load_customer_addresses(
            clean_engine,
            addresses,
        )

    assert fetch_addresses(clean_engine) == []


def test_empty_address_load(clean_engine):
    result = load_customer_addresses(
        clean_engine,
        [],
    )

    assert result == {
        "inserted": 0,
        "skipped": 0,
    }

    assert fetch_addresses(clean_engine) == []


@pytest.mark.parametrize(
    "batch_size",
    [0, -1, 1.5, "2", True],
)
def test_invalid_batch_size(
    clean_engine,
    seeded_addresses,
    batch_size,
):
    with pytest.raises(
        ValueError,
        match="Batch size must be a positive integer",
    ):
        load_customer_addresses(
            clean_engine,
            seeded_addresses,
            batch_size=batch_size,
        )

    assert fetch_addresses(clean_engine) == []


def test_crm_seed_script_end_to_end(clean_engine):
    """Verify the complete CRM seed command."""

    database_url = clean_engine.url

    # Additional protection against unsafe database targets.
    assert database_url.database == "omnicommerce_crm_test"
    assert database_url.host == "127.0.0.1"
    assert database_url.port == 3308

    test_environment = os.environ.copy()

    test_environment.update({
        "CRM_DB_HOST": database_url.host,
        "CRM_DB_PORT": str(database_url.port),
        "CRM_DB_NAME": database_url.database,
        "CRM_DB_USER": database_url.username,
        "CRM_DB_PASSWORD": database_url.password,
    })

    command = [
        sys.executable,
        str(PROJECT_ROOT / "src" / "seed_crm.py"),
        "--count", "3",
        "--address-count", "5",
        "--batch-size", "2",
    ]

    first_run = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=test_environment,
        capture_output=True,
        text=True,
        check=True,
    )

    assert (
        "CRM seeding completed successfully."
        in first_run.stdout
    )

    with clean_engine.connect() as connection:

        customer_count = connection.execute(
            text("SELECT COUNT(*) FROM customers")
        ).scalar_one()

    assert customer_count == 3

    before = fetch_addresses(clean_engine)

    assert len(before) == 5

    second_run = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=test_environment,
        capture_output=True,
        text=True,
        check=True,
    )

    assert (
        "CRM seeding completed successfully."
        in second_run.stdout
    )

    with clean_engine.connect() as connection:

        customer_count = connection.execute(
            text("SELECT COUNT(*) FROM customers")
        ).scalar_one()

    assert customer_count == 3

    after = fetch_addresses(clean_engine)

    assert before == after
    assert len(after) == 5
