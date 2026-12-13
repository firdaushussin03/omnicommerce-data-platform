from datetime import timezone

import pytest

from sqlalchemy import text

from extract_customers import extract_customers
from generate_customers import generate_customers

from generate_orders import (
    ORDER_SIMULATION_START,
    generate_orders,
)

from load_customers import load_customers
from load_orders import load_orders
from validate_orders import validate_orders


def fetch_crm_customers(engine):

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

        return [
            dict(row)
            for row in result.mappings()
        ]


def fetch_ecommerce_orders(engine):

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


@pytest.fixture
def seeded_crm(clean_engine):

    generated_customers = generate_customers(100)

    # Deliberately use non-contiguous customer IDs.
    customers = generated_customers[::2]

    result = load_customers(
        engine=clean_engine,
        customers=customers,
        batch_size=10,
    )

    assert result == {
        "inserted": 50,
        "skipped": 0,
    }

    return clean_engine


# 01. Complete cross-database workflow.


def test_complete_cross_database_order_workflow(
    seeded_crm,
    clean_postgres_engine,
):

    source_before = fetch_crm_customers(
        seeded_crm
    )

    customers = extract_customers(
        seeded_crm
    )

    assert len(customers) == 50

    orders = generate_orders(
        customers=customers,
        order_count=1000,
        seed=42,
    )

    validate_orders(
        orders=orders,
        customers=customers,
        expected_count=1000,
    )

    result = load_orders(
        engine=clean_postgres_engine,
        orders=orders,
        customers=customers,
        batch_size=100,
    )

    assert result == {
        "inserted": 1000,
        "skipped": 0,
    }

    stored_orders = fetch_ecommerce_orders(
        clean_postgres_engine
    )

    assert len(stored_orders) == 1000

    # Reconcile all five stored order fields.
    assert stored_orders == orders

    # Independently build customer references
    # from the original MySQL records.
    customer_index = {
        customer["customer_id"]: customer[
            "created_at"
        ].replace(tzinfo=timezone.utc)

        for customer in source_before
    }

    # Verify cross-database referential integrity
    # and registration chronology.
    for order in stored_orders:

        customer_id = order["customer_id"]

        assert customer_id in customer_index

        assert (
            order["order_date"]
            >= customer_index[customer_id]
        )

    # Verify that the CRM source was not modified.
    assert (
        fetch_crm_customers(seeded_crm)
        == source_before
    )


# 02. Repeat the complete workflow.


def test_cross_database_workflow_is_idempotent(
    seeded_crm,
    clean_postgres_engine,
):

    first_customers = extract_customers(
        seeded_crm
    )

    first_orders = generate_orders(
        customers=first_customers,
        order_count=200,
        seed=42,
    )

    first_result = load_orders(
        engine=clean_postgres_engine,
        orders=first_orders,
        customers=first_customers,
        batch_size=50,
    )

    assert first_result == {
        "inserted": 200,
        "skipped": 0,
    }

    # Repeat extraction and generation instead
    # of reusing the first generated order list.
    second_customers = extract_customers(
        seeded_crm
    )

    second_orders = generate_orders(
        customers=second_customers,
        order_count=200,
        seed=42,
    )

    assert first_customers == second_customers

    assert first_orders == second_orders

    second_result = load_orders(
        engine=clean_postgres_engine,
        orders=second_orders,
        customers=second_customers,
        batch_size=25,
    )

    assert second_result == {
        "inserted": 0,
        "skipped": 200,
    }

    assert (
        fetch_ecommerce_orders(clean_postgres_engine)
        == first_orders
    )


# 03. Expand the generated order population.


def test_cross_database_order_population_expansion(
    seeded_crm,
    clean_postgres_engine,
):

    customers = extract_customers(
        seeded_crm
    )

    initial_orders = generate_orders(
        customers=customers,
        order_count=100,
        seed=42,
    )

    initial_result = load_orders(
        engine=clean_postgres_engine,
        orders=initial_orders,
        customers=customers,
        batch_size=25,
    )

    assert initial_result == {
        "inserted": 100,
        "skipped": 0,
    }

    expanded_orders = generate_orders(
        customers=customers,
        order_count=500,
        seed=42,
    )

    assert initial_orders == expanded_orders[:100]

    expanded_result = load_orders(
        engine=clean_postgres_engine,
        orders=expanded_orders,
        customers=customers,
        batch_size=50,
    )

    assert expanded_result == {
        "inserted": 400,
        "skipped": 100,
    }

    assert (
        fetch_ecommerce_orders(clean_postgres_engine)
        == expanded_orders
    )


# 04. Detect a customer removed after extraction.


def test_removed_source_customer_is_rejected(
    seeded_crm,
    clean_postgres_engine,
):

    customers = extract_customers(
        seeded_crm
    )

    orders = generate_orders(
        customers=customers,
        order_count=100,
        seed=42,
    )

    removed_customer_id = orders[0]["customer_id"]

    # Simulate another application deleting
    # a customer from the CRM source.
    with seeded_crm.begin() as connection:

        connection.execute(
            text("""
                DELETE FROM customers
                WHERE customer_id = :customer_id
            """),
            {
                "customer_id": removed_customer_id,
            },
        )

    refreshed_customers = extract_customers(
        seeded_crm
    )

    assert len(refreshed_customers) == 49

    assert all(
        customer["customer_id"] != removed_customer_id

        for customer in refreshed_customers
    )

    with pytest.raises(
        ValueError,
        match=f"Unknown customer ID: {removed_customer_id}",
    ):

        load_orders(
            engine=clean_postgres_engine,
            orders=orders,
            customers=refreshed_customers,
            batch_size=10,
        )

    assert (
        fetch_ecommerce_orders(clean_postgres_engine)
        == []
    )


# 05. Reject an order occurring before registration.


def test_order_before_actual_customer_registration(
    seeded_crm,
    clean_postgres_engine,
):

    customers = extract_customers(
        seeded_crm
    )

    late_customer = max(
        customers,
        key=lambda customer: customer["created_at"],
    )

    assert (
        late_customer["created_at"]
        > ORDER_SIMULATION_START
    )

    invalid_orders = [
        {
            "order_id": "ORD000001",

            "customer_id": late_customer["customer_id"],

            "order_date": ORDER_SIMULATION_START,

            "order_status": "CANCELLED",

            "updated_at": ORDER_SIMULATION_START,
        }
    ]

    with pytest.raises(
        ValueError,
        match="Order occurs before customer registration",
    ):

        load_orders(
            engine=clean_postgres_engine,
            orders=invalid_orders,
            customers=customers,
        )

    assert (
        fetch_ecommerce_orders(clean_postgres_engine)
        == []
    )


# 06. Rollback after an existing-order conflict.


def test_cross_database_workflow_rollback(
    seeded_crm,
    clean_postgres_engine,
):

    source_before = fetch_crm_customers(
        seeded_crm
    )

    customers = extract_customers(
        seeded_crm
    )

    orders = generate_orders(
        customers=customers,
        order_count=100,
        seed=42,
    )

    existing_order = next(
        order
        for order in orders
        if order["order_status"] == "DELIVERED"
    )

    new_order = next(
        order
        for order in orders
        if order["order_id"] != existing_order["order_id"]
    )

    load_orders(
        engine=clean_postgres_engine,
        orders=[existing_order],
        customers=customers,
    )

    conflicting_order = existing_order.copy()

    # Create a different but valid order state.
    conflicting_order["order_status"] = "CANCELLED"

    conflicting_order["updated_at"] = (
        conflicting_order["order_date"]
    )

    incoming_orders = [
        new_order,
        conflicting_order,
    ]

    validate_orders(
        orders=incoming_orders,
        customers=customers,
        expected_count=2,
    )

    with pytest.raises(
        ValueError,
        match=(
            "Conflicting order data: "
            f"{existing_order['order_id']}"
        ),
    ):

        load_orders(
            engine=clean_postgres_engine,
            orders=incoming_orders,
            customers=customers,
            batch_size=1,
        )

    # The newly inserted order must be rolled back.
    assert (
        fetch_ecommerce_orders(clean_postgres_engine)
        == [existing_order]
    )

    # The MySQL source must remain unchanged.
    assert (
        fetch_crm_customers(seeded_crm)
        == source_before
    )


# 07. Prevent order generation from an empty CRM.


def test_empty_crm_prevents_order_workflow(
    clean_engine,
    clean_postgres_engine,
):

    with pytest.raises(
        ValueError,
        match="No customer records available",
    ):

        customers = extract_customers(
            clean_engine
        )

        orders = generate_orders(
            customers=customers,
            order_count=100,
        )

        load_orders(
            engine=clean_postgres_engine,
            orders=orders,
            customers=customers,
        )

    assert (
        fetch_ecommerce_orders(clean_postgres_engine)
        == []
    )