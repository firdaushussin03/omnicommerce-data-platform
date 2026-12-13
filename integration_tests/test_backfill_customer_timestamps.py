import json

from datetime import datetime

import pytest

from sqlalchemy import text

import backfill_customer_timestamps as backfill

from generate_customers import generate_customers
from load_customers import load_customers


LEGACY_TIMESTAMP = datetime(
    2026, 11, 30, 5, 34, 47
)


def fetch_customers(engine):

    with engine.connect() as connection:

        result = connection.execute(
            text("""
                SELECT
                    customer_id,
                    full_name,
                    email,
                    created_at
                FROM customers
                ORDER BY customer_id
            """)
        )

        return [dict(row) for row in result.mappings()]


def fetch_addresses(engine):

    with engine.connect() as connection:

        result = connection.execute(
            text("""
                SELECT
                    address_id,
                    customer_id,
                    city,
                    state,
                    postcode
                FROM customer_addresses
                ORDER BY address_id
            """)
        )

        return [tuple(row) for row in result]


@pytest.fixture
def legacy_crm(clean_engine):

    customers = generate_customers(3)

    load_customers(
        clean_engine,
        customers,
    )

    # Simulate the original database-generated
    # registration timestamps.
    with clean_engine.begin() as connection:

        connection.execute(
            text("""
                UPDATE customers
                SET created_at = :created_at
            """),
            {"created_at": LEGACY_TIMESTAMP},
        )

        connection.execute(
            text("""
                INSERT INTO customer_addresses (
                    address_id,
                    customer_id,
                    city,
                    state,
                    postcode
                )
                VALUES (
                    'ADDR00001',
                    'CUST00001',
                    'Seremban',
                    'Negeri Sembilan',
                    '70000'
                )
            """)
        )

    return clean_engine


def test_backfill_dry_run_does_not_modify_records(
    legacy_crm,
):

    before = fetch_customers(legacy_crm)

    result = backfill.backfill_customer_timestamps(
        engine=legacy_crm,
        customer_count=3,
        target="test",
    )

    assert result == {
        "planned": 3,
        "updated": 0,
        "skipped": 0,
    }

    assert fetch_customers(legacy_crm) == before


def test_backfill_apply_and_idempotent_rerun(
    legacy_crm,
    tmp_path,
):

    backup_path = tmp_path / "backup.json"

    addresses_before = fetch_addresses(
        legacy_crm
    )

    result = backfill.backfill_customer_timestamps(
        engine=legacy_crm,
        customer_count=3,
        target="test",
        batch_size=1,
        apply=True,
        backup_path=backup_path,
    )

    assert result == {
        "planned": 3,
        "updated": 3,
        "skipped": 0,
    }

    expected = [
        {
            **customer,
            "created_at": customer[
                "created_at"
            ].replace(tzinfo=None),
        }
        for customer in generate_customers(3)
    ]

    assert fetch_customers(legacy_crm) == expected

    assert (
        fetch_addresses(legacy_crm)
        == addresses_before
    )

    backup = json.loads(
        backup_path.read_text(encoding="utf-8")
    )

    assert backup["record_count"] == 3

    assert (
        backup["database"]
        == "omnicommerce_crm_test"
    )

    assert all(
        record["old_created_at"]
        == LEGACY_TIMESTAMP.isoformat()
        for record in backup["records"]
    )

    original_backup = backup_path.read_bytes()

    rerun = backfill.backfill_customer_timestamps(
        engine=legacy_crm,
        customer_count=3,
        target="test",
        apply=True,
        backup_path=backup_path,
    )

    assert rerun == {
        "planned": 0,
        "updated": 0,
        "skipped": 3,
    }

    assert (
        backup_path.read_bytes()
        == original_backup
    )

    # Verify the normal customer loader now accepts
    # the backfilled records as identical.
    assert load_customers(
        legacy_crm,
        generate_customers(3),
    ) == {
        "inserted": 0,
        "skipped": 3,
    }


def test_backfill_rejects_customer_identity_conflict(
    legacy_crm,
    tmp_path,
):

    with legacy_crm.begin() as connection:

        connection.execute(
            text("""
                UPDATE customers
                SET full_name = 'Unexpected Name'
                WHERE customer_id = 'CUST00001'
            """)
        )

    before = fetch_customers(legacy_crm)

    backup_path = tmp_path / "backup.json"

    with pytest.raises(
        ValueError,
        match="Customer identity mismatch",
    ):
        backfill.backfill_customer_timestamps(
            engine=legacy_crm,
            customer_count=3,
            target="test",
            apply=True,
            backup_path=backup_path,
        )

    assert fetch_customers(legacy_crm) == before

    assert not backup_path.exists()


def test_backfill_rejects_unknown_timestamp(
    legacy_crm,
    tmp_path,
):

    with legacy_crm.begin() as connection:

        connection.execute(
            text("""
                UPDATE customers
                SET created_at = :created_at
                WHERE customer_id = 'CUST00002'
            """),
            {
                "created_at": datetime(
                    2025, 1, 1
                ),
            },
        )

    before = fetch_customers(legacy_crm)

    backup_path = tmp_path / "backup.json"

    with pytest.raises(
        ValueError,
        match="Unexpected existing timestamp",
    ):
        backfill.backfill_customer_timestamps(
            engine=legacy_crm,
            customer_count=3,
            target="test",
            apply=True,
            backup_path=backup_path,
        )

    assert fetch_customers(legacy_crm) == before

    assert not backup_path.exists()


@pytest.mark.parametrize(
    "requested_count",
    [2, 4],
)
def test_backfill_rejects_dataset_mismatch(
    legacy_crm,
    requested_count,
):

    before = fetch_customers(legacy_crm)

    with pytest.raises(
        ValueError,
        match="Customer dataset mismatch",
    ):
        backfill.backfill_customer_timestamps(
            engine=legacy_crm,
            customer_count=requested_count,
            target="test",
        )

    assert fetch_customers(legacy_crm) == before


def test_backfill_requires_recovery_backup(
    legacy_crm,
):

    before = fetch_customers(legacy_crm)

    with pytest.raises(
        ValueError,
        match="recovery backup path is required",
    ):
        backfill.backfill_customer_timestamps(
            engine=legacy_crm,
            customer_count=3,
            target="test",
            apply=True,
        )

    assert fetch_customers(legacy_crm) == before


def test_backfill_does_not_overwrite_existing_backup(
    legacy_crm,
    tmp_path,
):

    backup_path = tmp_path / "backup.json"

    backup_path.write_text(
        "Existing recovery information.",
        encoding="utf-8",
    )

    before = fetch_customers(legacy_crm)

    with pytest.raises(FileExistsError):

        backfill.backfill_customer_timestamps(
            engine=legacy_crm,
            customer_count=3,
            target="test",
            apply=True,
            backup_path=backup_path,
        )

    assert fetch_customers(legacy_crm) == before

    assert backup_path.read_text(
        encoding="utf-8"
    ) == "Existing recovery information."


def test_backfill_rolls_back_when_reconciliation_fails(
    legacy_crm,
    tmp_path,
    monkeypatch,
):

    before = fetch_customers(legacy_crm)

    original_reader = backfill._read_customers

    calls = 0

    def fail_during_reconciliation(
        connection,
        lock=False,
    ):

        nonlocal calls

        calls += 1

        result = original_reader(
            connection,
            lock=lock,
        )

        if calls == 2:
            raise RuntimeError(
                "Simulated reconciliation failure."
            )

        return result

    monkeypatch.setattr(
        backfill,
        "_read_customers",
        fail_during_reconciliation,
    )

    backup_path = tmp_path / "backup.json"

    with pytest.raises(
        RuntimeError,
        match="Simulated reconciliation failure",
    ):
        backfill.backfill_customer_timestamps(
            engine=legacy_crm,
            customer_count=3,
            target="test",
            batch_size=1,
            apply=True,
            backup_path=backup_path,
        )

    assert calls == 2

    assert fetch_customers(legacy_crm) == before

    assert backup_path.exists()


def test_backfill_rejects_wrong_database_target(
    legacy_crm,
):

    with pytest.raises(
        RuntimeError,
        match="Unsafe mysql database target",
    ):
        backfill.backfill_customer_timestamps(
            engine=legacy_crm,
            customer_count=3,
            target="development",
        )


def test_postgresql_transaction_guard(
    postgres_test_engine,
):

    # Verify the empty transaction tables are accepted.
    backfill.verify_no_ecommerce_transactions(
        postgres_test_engine,
        target="test",
    )

    order_id = "ORD_BACKFILL_TEST"

    with postgres_test_engine.begin() as connection:

        connection.execute(
            text("""
                INSERT INTO public.orders (
                    order_id,
                    customer_id
                )
                VALUES (
                    :order_id,
                    'CUST00001'
                )
            """),
            {"order_id": order_id},
        )

    try:

        with pytest.raises(
            RuntimeError,
            match="Existing e-commerce transactions",
        ):
            backfill.verify_no_ecommerce_transactions(
                postgres_test_engine,
                target="test",
            )

    finally:

        with postgres_test_engine.begin() as connection:

            connection.execute(
                text("""
                    DELETE FROM public.orders
                    WHERE order_id = :order_id
                """),
                {"order_id": order_id},
            )