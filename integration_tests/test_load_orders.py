from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from sqlalchemy import text

import load_orders as order_loader

from load_orders import load_orders


@pytest.fixture
def customers():

    return [
        {
            "customer_id": "CUST00001",
            "created_at": datetime(
                2024, 6, 15,
                tzinfo=timezone.utc,
            ),
        },
        {
            "customer_id": "CUST00002",
            "created_at": datetime(
                2025, 7, 20,
                tzinfo=timezone.utc,
            ),
        },
    ]


@pytest.fixture
def orders():

    return [
        {
            "order_id": f"ORD{number:06d}",

            "customer_id": "CUST00001",

            "order_date": datetime(
                2026, 6, number,
                tzinfo=timezone.utc,
            ),

            "order_status": "DELIVERED",

            "updated_at": datetime(
                2026, 6, number + 2,
                tzinfo=timezone.utc,
            ),
        }

        for number in range(1, 4)
    ]


def fetch_orders(engine):

    with engine.connect() as connection:

        result = connection.execute(
            text("""
                SELECT
                    order_id,
                    customer_id,
                    order_date,
                    order_status,
                    updated_at
                FROM public.orders
                ORDER BY order_id
            """)
        )

        return [
            dict(row)
            for row in result.mappings()
        ]


# 01. First successful load.


def test_insert_new_orders(
    clean_postgres_engine,
    customers,
    orders,
):

    original_orders = deepcopy(orders)

    result = load_orders(
        engine=clean_postgres_engine,
        orders=orders,
        customers=customers,
        batch_size=2,
    )

    assert result == {
        "inserted": 3,
        "skipped": 0,
    }

    assert fetch_orders(
        clean_postgres_engine
    ) == original_orders

    assert orders == original_orders


# 02. Idempotent rerun.


def test_identical_order_load_is_idempotent(
    clean_postgres_engine,
    customers,
    orders,
):

    load_orders(
        clean_postgres_engine,
        orders,
        customers,
        batch_size=2,
    )

    result = load_orders(
        clean_postgres_engine,
        orders,
        customers,
        batch_size=1,
    )

    assert result == {
        "inserted": 0,
        "skipped": 3,
    }

    assert fetch_orders(
        clean_postgres_engine
    ) == orders


# 03. Partially existing dataset.


def test_insert_only_missing_orders(
    clean_postgres_engine,
    customers,
    orders,
):

    load_orders(
        clean_postgres_engine,
        orders[:2],
        customers,
    )

    result = load_orders(
        clean_postgres_engine,
        orders,
        customers,
        batch_size=2,
    )

    assert result == {
        "inserted": 1,
        "skipped": 2,
    }

    assert fetch_orders(
        clean_postgres_engine
    ) == orders


# 04. Detect conflicts across all non-key fields.


@pytest.mark.parametrize(
    "field,new_value",
    [
        (
            "customer_id",
            "CUST00002",
        ),
        (
            "order_date",
            datetime(
                2026, 6, 1, 1,
                tzinfo=timezone.utc,
            ),
        ),
        (
            "order_status",
            "CANCELLED",
        ),
        (
            "updated_at",
            datetime(
                2026, 6, 3, 1,
                tzinfo=timezone.utc,
            ),
        ),
    ],
)
def test_conflicting_order_data_is_rejected(
    clean_postgres_engine,
    customers,
    orders,
    field,
    new_value,
):

    load_orders(
        clean_postgres_engine,
        orders,
        customers,
    )

    conflicting_orders = deepcopy(orders)

    conflicting_orders[0][field] = new_value

    with pytest.raises(
        ValueError,
        match="Conflicting order data: ORD000001",
    ):

        load_orders(
            clean_postgres_engine,
            conflicting_orders,
            customers,
        )

    assert fetch_orders(
        clean_postgres_engine
    ) == orders


# 05. Rollback when a later batch fails.


def test_rollback_when_later_batch_conflicts(
    clean_postgres_engine,
    customers,
    orders,
):

    existing_order = orders[0]

    load_orders(
        clean_postgres_engine,
        [existing_order],
        customers,
    )

    conflicting_order = existing_order.copy()

    conflicting_order["customer_id"] = (
        "CUST00002"
    )

    incoming_orders = [
        orders[1],
        conflicting_order,
    ]

    with pytest.raises(
        ValueError,
        match="Conflicting order data: ORD000001",
    ):

        load_orders(
            clean_postgres_engine,
            incoming_orders,
            customers,
            batch_size=1,
        )

    # The first new order must be rolled back.
    assert fetch_orders(
        clean_postgres_engine
    ) == [existing_order]


# 06. Empty order batch.


def test_empty_order_load(
    clean_postgres_engine,
    customers,
):

    result = load_orders(
        clean_postgres_engine,
        [],
        customers,
    )

    assert result == {
        "inserted": 0,
        "skipped": 0,
    }

    assert fetch_orders(
        clean_postgres_engine
    ) == []


# 07. Invalid batch size.


@pytest.mark.parametrize(
    "invalid_batch_size",
    [0, -1, True, 1.5],
)
def test_invalid_batch_size(
    clean_postgres_engine,
    customers,
    orders,
    invalid_batch_size,
):

    with pytest.raises(
        ValueError,
        match="Batch size must be a positive integer",
    ):

        load_orders(
            clean_postgres_engine,
            orders,
            customers,
            batch_size=invalid_batch_size,
        )

    assert fetch_orders(
        clean_postgres_engine
    ) == []


# 08. Incorrect database technology.


def test_order_loader_rejects_mysql_engine(
    test_engine,
    customers,
    orders,
):

    with pytest.raises(
        ValueError,
        match="Order loading requires a PostgreSQL engine",
    ):

        load_orders(
            test_engine,
            orders,
            customers,
        )


# 09. Duplicate IDs in the incoming batch.


def test_duplicate_incoming_order_ids_are_rejected(
    clean_postgres_engine,
    customers,
    orders,
):

    orders[2]["order_id"] = (
        orders[0]["order_id"]
    )

    with pytest.raises(
        ValueError,
        match="Duplicate order ID",
    ):

        load_orders(
            clean_postgres_engine,
            orders,
            customers,
            batch_size=1,
        )

    assert fetch_orders(
        clean_postgres_engine
    ) == []


# 10. Invalid customer reference.


def test_unknown_customer_reference_is_rejected(
    clean_postgres_engine,
    customers,
    orders,
):

    orders[2]["customer_id"] = "CUST99999"

    with pytest.raises(
        ValueError,
        match="Unknown customer ID: CUST99999",
    ):

        load_orders(
            clean_postgres_engine,
            orders,
            customers,
            batch_size=1,
        )

    assert fetch_orders(
        clean_postgres_engine
    ) == []


# 11. Rollback when reconciliation fails.


def test_reconciliation_failure_rolls_back(
    clean_postgres_engine,
    customers,
    orders,
    monkeypatch,
):

    original_fetch = order_loader._fetch_orders

    calls = 0

    def simulate_reconciliation_failure(
        connection,
        order_ids,
    ):

        nonlocal calls

        calls += 1

        stored = original_fetch(
            connection,
            order_ids,
        )

        # First call: inspect existing records.
        # Second call: reconcile after insertion.
        if calls == 2:

            assert len(stored) == 2

            return {}

        return stored

    monkeypatch.setattr(
        order_loader,
        "_fetch_orders",
        simulate_reconciliation_failure,
    )

    with pytest.raises(
        RuntimeError,
        match="Order batch reconciliation failed",
    ):

        load_orders(
            clean_postgres_engine,
            orders,
            customers,
            batch_size=2,
        )

    assert calls == 2

    assert fetch_orders(
        clean_postgres_engine
    ) == []


# 12. Preserve records outside the incoming batch.


def test_existing_unrelated_orders_are_preserved(
    clean_postgres_engine,
    customers,
    orders,
):

    load_orders(
        clean_postgres_engine,
        [orders[0]],
        customers,
    )

    result = load_orders(
        clean_postgres_engine,
        orders[1:],
        customers,
    )

    assert result == {
        "inserted": 2,
        "skipped": 0,
    }

    assert fetch_orders(
        clean_postgres_engine
    ) == orders