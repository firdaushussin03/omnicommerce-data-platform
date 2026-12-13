import pytest

from sqlalchemy import text

import seed_ecommerce as ecommerce_seeder

from extract_customers import extract_customers
from generate_customers import generate_customers
from generate_orders import (
    MAX_ORDER_COUNT,
    generate_orders,
)
from load_customers import load_customers
from seed_ecommerce import seed_ecommerce


def configure_test_environment(
    monkeypatch,
    prefix,
    engine,
):

    url = engine.url

    settings = {
        "HOST": url.host,
        "PORT": str(url.port),
        "NAME": url.database,
        "USER": url.username,
        "PASSWORD": url.password,
    }

    for name, value in settings.items():

        monkeypatch.setenv(
            f"{prefix}_DB_{name}",
            value,
        )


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


def fetch_population(engine):

    with engine.connect() as connection:

        return dict(
            connection.execute(
                text("""
                    SELECT
                        (
                            SELECT COUNT(*)
                            FROM public.products
                        ) AS products,
                        (
                            SELECT COUNT(*)
                            FROM public.orders
                        ) AS orders
                """)
            ).mappings().one()
        )


@pytest.fixture
def seed_environment(
    monkeypatch,
    clean_engine,
    clean_postgres_engine,
):

    configure_test_environment(
        monkeypatch,
        "CRM",
        clean_engine,
    )

    configure_test_environment(
        monkeypatch,
        "ECOMMERCE",
        clean_postgres_engine,
    )

    return clean_engine, clean_postgres_engine


@pytest.fixture
def seeded_environment(seed_environment):

    crm_engine, ecommerce_engine = (
        seed_environment
    )

    customers = generate_customers(100)

    load_customers(
        engine=crm_engine,
        customers=customers,
        batch_size=25,
    )

    return crm_engine, ecommerce_engine


# 01. Complete orchestration and idempotent rerun.


def test_ecommerce_orders_seed_end_to_end(
    seeded_environment,
):

    crm_engine, ecommerce_engine = (
        seeded_environment
    )

    seed_ecommerce(
        product_count=10,
        batch_size=25,
        order_count=200,
        seed=42,
        target="test",
    )

    assert fetch_population(
        ecommerce_engine
    ) == {
        "products": 10,
        "orders": 200,
    }

    customers = extract_customers(
        crm_engine
    )

    expected_orders = generate_orders(
        customers=customers,
        order_count=200,
        seed=42,
    )

    stored_orders = fetch_orders(
        ecommerce_engine
    )

    assert stored_orders == expected_orders

    # Repeat the complete orchestration
    # using a different batch size.

    seed_ecommerce(
        product_count=10,
        batch_size=50,
        order_count=200,
        seed=42,
        target="test",
    )

    assert fetch_population(
        ecommerce_engine
    ) == {
        "products": 10,
        "orders": 200,
    }

    assert (
        fetch_orders(ecommerce_engine)
        == stored_orders
    )


# 02. Population expansion and shrink protection.


def test_order_population_growth_and_shrink(
    seeded_environment,
):

    _, ecommerce_engine = seeded_environment

    seed_ecommerce(
        product_count=10,
        batch_size=25,
        order_count=100,
        target="test",
    )

    initial_orders = fetch_orders(
        ecommerce_engine
    )

    seed_ecommerce(
        product_count=10,
        batch_size=25,
        order_count=200,
        target="test",
    )

    expanded_orders = fetch_orders(
        ecommerce_engine
    )

    assert len(expanded_orders) == 200

    assert (
        expanded_orders[:100]
        == initial_orders
    )

    # Attempt to expand products while requesting
    # fewer orders than already exist.
    #
    # The order preflight check must reject this
    # before the product loader writes anything.

    with pytest.raises(
        ValueError,
        match="Existing orders outside the target dataset",
    ):

        seed_ecommerce(
            product_count=20,
            batch_size=25,
            order_count=50,
            target="test",
        )

    assert fetch_population(
        ecommerce_engine
    ) == {
        "products": 10,
        "orders": 200,
    }

    assert (
        fetch_orders(ecommerce_engine)
        == expanded_orders
    )


# 03. Reject mixed database environments.


@pytest.mark.parametrize(
    "variable,unsafe_port,error_message",
    [
        (
            "CRM_DB_PORT",
            "3307",
            "Unsafe CRM database configuration",
        ),
        (
            "ECOMMERCE_DB_PORT",
            "5439",
            "Unsafe database configuration",
        ),
    ],
)
def test_ecommerce_seed_rejects_mixed_targets(
    seeded_environment,
    monkeypatch,
    variable,
    unsafe_port,
    error_message,
):

    _, ecommerce_engine = seeded_environment

    monkeypatch.setenv(
        variable,
        unsafe_port,
    )

    with pytest.raises(
        RuntimeError,
        match=error_message,
    ):

        seed_ecommerce(
            product_count=10,
            batch_size=25,
            order_count=100,
            target="test",
        )

    assert fetch_population(
        ecommerce_engine
    ) == {
        "products": 0,
        "orders": 0,
    }


# 04. Reject an empty CRM before loading products.


def test_empty_crm_prevents_all_seed_writes(
    seed_environment,
):

    _, ecommerce_engine = seed_environment

    with pytest.raises(
        ValueError,
        match="No customer records available",
    ):

        seed_ecommerce(
            product_count=10,
            batch_size=25,
            order_count=100,
            target="test",
        )

    assert fetch_population(
        ecommerce_engine
    ) == {
        "products": 0,
        "orders": 0,
    }


# 05. Preserve product-only execution behaviour.


def test_product_only_mode_preserves_orders(
    seeded_environment,
    monkeypatch,
):

    _, ecommerce_engine = seeded_environment

    seed_ecommerce(
        product_count=10,
        batch_size=25,
        order_count=100,
        target="test",
    )

    original_orders = fetch_orders(
        ecommerce_engine
    )

    def unexpected_crm_configuration():

        raise AssertionError(
            "Product-only mode must not load CRM configuration."
        )

    monkeypatch.setattr(
        ecommerce_seeder,
        "load_crm_config",
        unexpected_crm_configuration,
    )

    # Omit order_count intentionally.

    seed_ecommerce(
        product_count=20,
        batch_size=25,
        target="test",
    )

    assert fetch_population(
        ecommerce_engine
    ) == {
        "products": 20,
        "orders": 100,
    }

    assert (
        fetch_orders(ecommerce_engine)
        == original_orders
    )


# 06. Reject invalid order counts.


@pytest.mark.parametrize(
    "invalid_count,error_type,error_message",
    [
        (
            0,
            ValueError,
            "Order count must be between",
        ),
        (
            -1,
            ValueError,
            "Order count must be between",
        ),
        (
            MAX_ORDER_COUNT + 1,
            ValueError,
            "Order count must be between",
        ),
        (
            True,
            TypeError,
            "Order count must be an integer",
        ),
    ],
)
def test_ecommerce_seed_rejects_invalid_order_count(
    invalid_count,
    error_type,
    error_message,
):

    with pytest.raises(
        error_type,
        match=error_message,
    ):

        seed_ecommerce(
            product_count=10,
            batch_size=25,
            order_count=invalid_count,
            target="test",
        )


# 07. Verify separate product and order
# transaction boundaries.


def test_order_conflict_preserves_committed_products(
    seeded_environment,
):

    _, ecommerce_engine = seeded_environment

    seed_ecommerce(
        product_count=10,
        batch_size=25,
        order_count=100,
        target="test",
    )

    stored_orders = fetch_orders(
        ecommerce_engine
    )

    delivered_order = next(
        order
        for order in stored_orders
        if order["order_status"] == "DELIVERED"
    )

    conflicting_order_id = (
        delivered_order["order_id"]
    )

    # Simulate an external application modifying
    # an existing order after the initial seed.

    with ecommerce_engine.begin() as connection:

        connection.execute(
            text("""
                UPDATE public.orders
                SET
                    order_status = 'CANCELLED',
                    updated_at = order_date
                WHERE order_id = :order_id
            """),
            {"order_id": conflicting_order_id},
        )

    orders_before = fetch_orders(
        ecommerce_engine
    )

    with pytest.raises(
        ValueError,
        match=(
            "Conflicting order data: "
            f"{conflicting_order_id}"
        ),
    ):

        seed_ecommerce(
            product_count=20,
            batch_size=25,
            order_count=200,
            target="test",
        )

    # Products committed in their own transaction.
    # The conflicting order load was rolled back.

    assert fetch_population(
        ecommerce_engine
    ) == {
        "products": 20,
        "orders": 100,
    }

    assert (
        fetch_orders(ecommerce_engine)
        == orders_before
    )