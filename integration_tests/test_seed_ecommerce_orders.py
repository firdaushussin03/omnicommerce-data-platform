import subprocess
import sys

import pytest

from sqlalchemy import text

import seed_ecommerce as ecommerce_seeder

from extract_customers import extract_customers
from extract_order_item_references import extract_order_item_references
from generate_order_items import generate_order_items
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


# 08. Order item orchestration and CLI integration.


def fetch_order_items(engine):
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(text("""
            SELECT order_item_id, order_id, product_id, quantity, unit_price
            FROM public.order_items
            ORDER BY order_item_id
        """)).mappings()]


def test_ecommerce_item_seed_end_to_end(seeded_environment, capsys):
    _, engine = seeded_environment
    kwargs = dict(product_count=10, order_count=100, target="test",
                  include_order_items=True, seed=42)

    seed_ecommerce(batch_size=25, **kwargs)
    output = capsys.readouterr().out
    orders, products = extract_order_item_references(engine)
    expected = generate_order_items(orders, products, seed=42)
    assert fetch_order_items(engine) == expected
    assert f"Inserted: {len(expected):,}" in output.split("\nOrder items\n")[1]

    seed_ecommerce(batch_size=7, **kwargs)
    output = capsys.readouterr().out.split("\nOrder items\n")[1]
    assert "Inserted: 0" in output
    assert f"Skipped: {len(expected):,}" in output
    assert fetch_order_items(engine) == expected


def test_ecommerce_item_seed_expands_orders(seeded_environment):
    _, engine = seeded_environment
    kwargs = dict(product_count=10, batch_size=25, target="test",
                  include_order_items=True, seed=42)

    seed_ecommerce(order_count=100, **kwargs)
    original = fetch_order_items(engine)
    seed_ecommerce(order_count=200, **kwargs)

    expanded = fetch_order_items(engine)
    orders, products = extract_order_item_references(engine)
    assert len(orders) == 200
    assert len(expanded) > len(original)
    assert expanded[:len(original)] == original
    assert expanded == generate_order_items(orders, products, seed=42)


def test_ecommerce_default_mode_does_not_seed_items(seeded_environment, monkeypatch):
    _, engine = seeded_environment

    def unexpected_item_seed(*args, **kwargs):
        pytest.fail("Order item seeding must be explicitly enabled.")

    monkeypatch.setattr(ecommerce_seeder, "seed_order_items", unexpected_item_seed)
    seed_ecommerce(product_count=10, batch_size=25, order_count=100, target="test")
    assert fetch_population(engine) == {"products": 10, "orders": 100}
    assert fetch_order_items(engine) == []


@pytest.mark.parametrize("flag,order_count,error,match", [
    (True, None, ValueError, "requires an order count"),
    (1, 100, TypeError, "must be a boolean"),
    ("true", 100, TypeError, "must be a boolean"),
])
def test_ecommerce_rejects_invalid_item_options(monkeypatch, flag, order_count, error, match):
    def unexpected_configuration():
        pytest.fail("Invalid arguments must be rejected before configuration.")

    monkeypatch.setattr(ecommerce_seeder, "load_ecommerce_config", unexpected_configuration)
    with pytest.raises(error, match=match):
        seed_ecommerce(product_count=10, batch_size=25, order_count=order_count,
                       target="test", include_order_items=flag)


@pytest.mark.parametrize("include_items", [False, True])
def test_ecommerce_preserves_catalog_after_item_seed(seeded_environment, include_items):
    _, engine = seeded_environment
    seed_ecommerce(product_count=10, batch_size=25, order_count=100,
                   target="test", include_order_items=True)
    original = fetch_order_items(engine)

    with pytest.raises(ValueError, match="Cannot expand the product catalog"):
        seed_ecommerce(product_count=20, batch_size=25, target="test",
                       order_count=200 if include_items else None,
                       include_order_items=include_items)

    assert fetch_population(engine) == {"products": 10, "orders": 100}
    assert fetch_order_items(engine) == original


def test_item_conflict_preserves_committed_parent_stages(seeded_environment):
    _, engine = seeded_environment
    kwargs = dict(product_count=10, batch_size=25, target="test",
                  include_order_items=True, seed=42)
    seed_ecommerce(order_count=100, **kwargs)
    with engine.begin() as connection:
        connection.execute(text("""
            UPDATE public.order_items
            SET quantity = CASE WHEN quantity = 4 THEN 1 ELSE 4 END
            WHERE order_item_id = 'OIT000001'
        """))
    original = fetch_order_items(engine)

    with pytest.raises(ValueError, match="Conflicting order item data: OIT000001"):
        seed_ecommerce(order_count=200, **kwargs)

    assert fetch_population(engine) == {"products": 10, "orders": 200}
    assert fetch_order_items(engine) == original


def test_ecommerce_cli_item_option(seeded_environment):
    _, engine = seeded_environment
    result = subprocess.run(
        [sys.executable, ecommerce_seeder.__file__,
         "--product-count", "10", "--order-count", "100",
         "--batch-size", "25", "--target", "test", "--include-order-items"],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "PASS: Order item loading and reconciliation successful." in result.stdout
    orders, products = extract_order_item_references(engine)
    assert fetch_order_items(engine) == generate_order_items(orders, products, seed=42)


def test_ecommerce_cli_rejects_items_without_order_count():
    result = subprocess.run(
        [sys.executable, ecommerce_seeder.__file__, "--include-order-items", "--target", "test"],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 2
    assert "--include-order-items requires --order-count" in result.stderr
