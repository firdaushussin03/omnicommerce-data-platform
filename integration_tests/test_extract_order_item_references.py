from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text

from extract_order_item_references import (
    extract_order_item_references,
)


def insert_orders(connection):
    connection.execute(text("""
        INSERT INTO public.orders (
            order_id,
            customer_id,
            order_date,
            order_status,
            updated_at
        )
        VALUES
        (
            'ORD000002',
            'CUST00002',
            '2026-02-01 10:00:00+00',
            'DELIVERED',
            '2026-02-05 10:00:00+00'
        ),
        (
            'ORD000001',
            'CUST00001',
            '2026-01-01 10:00:00+00',
            'CANCELLED',
            '2026-01-02 10:00:00+00'
        )
    """))


def insert_products(connection):
    connection.execute(text("""
        INSERT INTO public.products (
            product_id,
            sku,
            product_name,
            unit_price,
            is_active,
            created_at,
            updated_at
        )
        VALUES
        (
            'PROD00002',
            'TEST-00002',
            'Inactive test product',
            50.00,
            FALSE,
            '2025-02-01 10:00:00+00',
            '2025-02-01 10:00:00+00'
        ),
        (
            'PROD00001',
            'TEST-00001',
            'Active test product',
            25.50,
            TRUE,
            '2025-01-01 10:00:00+00',
            '2025-01-01 10:00:00+00'
        )
    """))


def test_extract_order_and_product_references(
    clean_postgres_engine,
):
    with clean_postgres_engine.begin() as connection:
        insert_orders(connection)
        insert_products(connection)

    orders, products = extract_order_item_references(
        clean_postgres_engine
    )

    assert len(orders) == 2
    assert len(products) == 2

    assert orders == [
        {
            "order_id": "ORD000001",
            "order_date": datetime(
                2026, 1, 1, 10,
                tzinfo=timezone.utc,
            ),
        },
        {
            "order_id": "ORD000002",
            "order_date": datetime(
                2026, 2, 1, 10,
                tzinfo=timezone.utc,
            ),
        },
    ]

    assert products == [
        {
            "product_id": "PROD00001",
            "unit_price": Decimal("25.50"),
            "is_active": True,
            "created_at": datetime(
                2025, 1, 1, 10,
                tzinfo=timezone.utc,
            ),
        },
        {
            "product_id": "PROD00002",
            "unit_price": Decimal("50.00"),
            "is_active": False,
            "created_at": datetime(
                2025, 2, 1, 10,
                tzinfo=timezone.utc,
            ),
        },
    ]


def test_repeated_extraction_returns_identical_references(
    clean_postgres_engine,
):
    with clean_postgres_engine.begin() as connection:
        insert_orders(connection)
        insert_products(connection)

    first_result = extract_order_item_references(
        clean_postgres_engine
    )

    second_result = extract_order_item_references(
        clean_postgres_engine
    )

    assert first_result == second_result

    with clean_postgres_engine.connect() as connection:
        order_count = connection.execute(
            text("SELECT COUNT(*) FROM public.orders")
        ).scalar_one()

        product_count = connection.execute(
            text("SELECT COUNT(*) FROM public.products")
        ).scalar_one()

        item_count = connection.execute(
            text("SELECT COUNT(*) FROM public.order_items")
        ).scalar_one()

    assert order_count == 2
    assert product_count == 2
    assert item_count == 0


def test_reject_empty_order_source(clean_postgres_engine):
    with clean_postgres_engine.begin() as connection:
        insert_products(connection)

    with pytest.raises(ValueError, match="No order records"):
        extract_order_item_references(
            clean_postgres_engine
        )


def test_reject_empty_product_source(clean_postgres_engine):
    with clean_postgres_engine.begin() as connection:
        insert_orders(connection)

    with pytest.raises(ValueError, match="No product records"):
        extract_order_item_references(
            clean_postgres_engine
        )