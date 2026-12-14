from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy.exc import IntegrityError

import pytest
from sqlalchemy import text

import load_order_items as loader_module

from load_order_items import load_order_items


@pytest.fixture
def dataset(clean_postgres_engine):

    orders = [
        {
            "order_id": f"ORD{number:06d}",
            "order_date": datetime(
                2026, 6, 1,
                tzinfo=timezone.utc,
            ),
        }
        for number in range(1, 3)
    ]

    prices = (
        Decimal("10.00"),
        Decimal("25.50"),
        Decimal("50.00"),
    )

    products = [
        {
            "product_id": f"PROD{number:05d}",
            "unit_price": price,
            "is_active": True,
            "created_at": datetime(
                2025, 1, 1,
                tzinfo=timezone.utc,
            ),
        }
        for number, price in enumerate(prices, start=1)
    ]

    items = [
        {
            "order_item_id": "OIT000001",
            "order_id": "ORD000001",
            "product_id": "PROD00001",
            "quantity": 2,
            "unit_price": Decimal("10.00"),
        },
        {
            "order_item_id": "OIT000002",
            "order_id": "ORD000002",
            "product_id": "PROD00001",
            "quantity": 1,
            "unit_price": Decimal("10.00"),
        },
        {
            "order_item_id": "OIT000003",
            "order_id": "ORD000001",
            "product_id": "PROD00002",
            "quantity": 3,
            "unit_price": Decimal("25.50"),
        },
    ]

    with clean_postgres_engine.begin() as connection:

        connection.execute(text("""
            INSERT INTO public.orders (
                order_id,
                customer_id,
                order_date,
                order_status,
                updated_at
            )
            VALUES (
                :order_id,
                'CUST00001',
                :order_date,
                'PENDING',
                :order_date
            )
        """), orders)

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
            VALUES (
                :product_id,
                :sku,
                :product_name,
                :unit_price,
                :is_active,
                :created_at,
                :created_at
            )
        """), [
            {
                **product,
                "sku": f"TEST-{product['product_id']}",
                "product_name": f"Test {product['product_id']}",
            }
            for product in products
        ])

    return items, orders, products


def fetch_items(engine):
    with engine.connect() as connection:
        result = connection.execute(text("""
            SELECT
                order_item_id,
                order_id,
                product_id,
                quantity,
                unit_price
            FROM public.order_items
            ORDER BY order_item_id
        """))

        return [
            dict(row)
            for row in result.mappings()
        ]


def insert_existing_items(engine, items):
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO public.order_items (
                order_item_id,
                order_id,
                product_id,
                quantity,
                unit_price
            )
            VALUES (
                :order_item_id,
                :order_id,
                :product_id,
                :quantity,
                :unit_price
            )
        """), items)


def test_insert_items(clean_postgres_engine, dataset):
    items, orders, products = dataset

    result = load_order_items(
        clean_postgres_engine,
        items,
        orders,
        products,
        batch_size=2,
    )

    assert result == {
        "inserted": 3,
        "skipped": 0,
    }

    assert fetch_items(clean_postgres_engine) == items


def test_financial_totals(clean_postgres_engine, dataset):
    load_order_items(
        clean_postgres_engine,
        *dataset,
    )

    with clean_postgres_engine.connect() as connection:
        totals = connection.execute(text("""
            SELECT
                COUNT(*) AS total_items,
                SUM(quantity) AS total_units,
                SUM(quantity * unit_price) AS total_value
            FROM public.order_items
        """)).mappings().one()

    assert totals["total_items"] == 3
    assert totals["total_units"] == 6
    assert totals["total_value"] == Decimal("106.50")


def test_identical_rerun_is_idempotent(
    clean_postgres_engine,
    dataset,
):
    items, _, _ = dataset

    first = load_order_items(
        clean_postgres_engine,
        *dataset,
    )

    second = load_order_items(
        clean_postgres_engine,
        *dataset,
    )

    assert first == {"inserted": 3, "skipped": 0}
    assert second == {"inserted": 0, "skipped": 3}

    assert fetch_items(clean_postgres_engine) == items


def test_insert_only_missing_items(
    clean_postgres_engine,
    dataset,
):
    items, _, _ = dataset

    insert_existing_items(
        clean_postgres_engine,
        items[:1],
    )

    result = load_order_items(
        clean_postgres_engine,
        *dataset,
        batch_size=2,
    )

    assert result == {
        "inserted": 2,
        "skipped": 1,
    }

    assert fetch_items(clean_postgres_engine) == items


def test_population_expansion(
    clean_postgres_engine,
    dataset,
):
    items, orders, products = dataset

    initial = load_order_items(
        clean_postgres_engine,
        items[:2],
        orders,
        products,
    )

    expanded = load_order_items(
        clean_postgres_engine,
        items,
        orders,
        products,
    )

    assert initial == {"inserted": 2, "skipped": 0}
    assert expanded == {"inserted": 1, "skipped": 2}

    assert fetch_items(clean_postgres_engine) == items


def test_reject_population_shrink(
    clean_postgres_engine,
    dataset,
):
    items, orders, products = dataset

    load_order_items(
        clean_postgres_engine,
        *dataset,
    )

    with pytest.raises(
        ValueError,
        match="outside the target dataset",
    ):
        load_order_items(
            clean_postgres_engine,
            items[:2],
            orders,
            products,
        )

    assert fetch_items(clean_postgres_engine) == items


@pytest.mark.parametrize(
    "field,value",
    [
        ("quantity", 4),
        ("unit_price", Decimal("99.99")),
        ("product_id", "PROD00003"),
        ("order_id", "ORD000002"),
    ],
)
def test_reject_conflicting_existing_item(
    clean_postgres_engine,
    dataset,
    field,
    value,
):
    items, _, _ = dataset

    conflicting_item = {
        **items[0],
        field: value,
    }

    insert_existing_items(
        clean_postgres_engine,
        [conflicting_item],
    )

    with pytest.raises(
        ValueError,
        match="Conflicting order item data",
    ):
        load_order_items(
            clean_postgres_engine,
            *dataset,
        )

    assert fetch_items(clean_postgres_engine) == [
        conflicting_item
    ]


def test_rollback_when_later_batch_conflicts(
    clean_postgres_engine,
    dataset,
):
    items, _, _ = dataset

    conflicting_item = {
        **items[2],
        "quantity": 4,
    }

    insert_existing_items(
        clean_postgres_engine,
        [conflicting_item],
    )

    with pytest.raises(
        ValueError,
        match="Conflicting order item data: OIT000003",
    ):
        load_order_items(
            clean_postgres_engine,
            *dataset,
            batch_size=2,
        )

    assert fetch_items(clean_postgres_engine) == [
        conflicting_item
    ]


@pytest.mark.parametrize(
    "statement",
    [
        """
        UPDATE public.products
        SET unit_price = 99.99
        WHERE product_id = 'PROD00001'
        """,
        """
        UPDATE public.products
        SET is_active = FALSE
        WHERE product_id = 'PROD00001'
        """,
        """
        UPDATE public.products
        SET created_at = '2025-02-01 00:00:00+00'
        WHERE product_id = 'PROD00001'
        """,
        """
        DELETE FROM public.products
        WHERE product_id = 'PROD00003'
        """,
    ],
)
def test_reject_changed_product_references(
    clean_postgres_engine,
    dataset,
    statement,
):
    with clean_postgres_engine.begin() as connection:
        connection.execute(text(statement))

    with pytest.raises(
        ValueError,
        match="Stored product references differ",
    ):
        load_order_items(
            clean_postgres_engine,
            *dataset,
        )

    assert fetch_items(clean_postgres_engine) == []


def test_reject_changed_order_references(
    clean_postgres_engine,
    dataset,
):
    with clean_postgres_engine.begin() as connection:
        connection.execute(text("""
            UPDATE public.orders
            SET
                order_date = '2026-07-01 00:00:00+00',
                updated_at = '2026-07-01 00:00:00+00'
            WHERE order_id = 'ORD000001'
        """))

    with pytest.raises(
        ValueError,
        match="Stored order references differ",
    ):
        load_order_items(
            clean_postgres_engine,
            *dataset,
        )

    assert fetch_items(clean_postgres_engine) == []


def test_reject_unknown_product(
    clean_postgres_engine,
    dataset,
):
    items, _, _ = dataset
    items[0]["product_id"] = "PROD99999"

    with pytest.raises(
        ValueError,
        match="Unknown product ID",
    ):
        load_order_items(
            clean_postgres_engine,
            *dataset,
        )

    assert fetch_items(clean_postgres_engine) == []


def test_reject_duplicate_product_lines(
    clean_postgres_engine,
    dataset,
):
    items, _, _ = dataset

    items.append({
        **items[0],
        "order_item_id": "OIT000004",
    })

    with pytest.raises(
        ValueError,
        match="Duplicate order-product pair",
    ):
        load_order_items(
            clean_postgres_engine,
            *dataset,
        )

    assert fetch_items(clean_postgres_engine) == []


@pytest.mark.parametrize(
    "batch_size",
    [0, -1, True, 1.5],
)
def test_reject_invalid_batch_size(
    clean_postgres_engine,
    dataset,
    batch_size,
):
    with pytest.raises(
        ValueError,
        match="Batch size must be a positive integer",
    ):
        load_order_items(
            clean_postgres_engine,
            *dataset,
            batch_size=batch_size,
        )

    assert fetch_items(clean_postgres_engine) == []


def test_reject_empty_item_population(
    clean_postgres_engine,
    dataset,
):
    _, orders, products = dataset

    with pytest.raises(
        ValueError,
        match="Invalid expected order item count",
    ):
        load_order_items(
            clean_postgres_engine,
            [],
            orders,
            products,
        )

    assert fetch_items(clean_postgres_engine) == []


def test_reject_wrong_database_engine(
    test_engine,
    dataset,
):
    with pytest.raises(
        ValueError,
        match="requires a PostgreSQL engine",
    ):
        load_order_items(
            test_engine,
            *dataset,
        )


def test_rollback_on_batch_reconciliation_failure(
    clean_postgres_engine,
    dataset,
    monkeypatch,
):
    original_fetch = loader_module._fetch_order_items
    calls = 0

    def failing_fetch(connection, item_ids):
        nonlocal calls
        calls += 1

        if calls == 2:
            return {}

        return original_fetch(
            connection,
            item_ids,
        )

    monkeypatch.setattr(
        loader_module,
        "_fetch_order_items",
        failing_fetch,
    )

    with pytest.raises(
        RuntimeError,
        match="batch reconciliation failed",
    ):
        load_order_items(
            clean_postgres_engine,
            *dataset,
            batch_size=2,
        )

    assert fetch_items(clean_postgres_engine) == []


def test_rollback_on_final_totals_failure(
    clean_postgres_engine,
    dataset,
    monkeypatch,
):
    monkeypatch.setattr(
        loader_module,
        "SELECT_ITEM_TOTALS",
        text("""
            SELECT
                COUNT(*) AS total_items,
                SUM(quantity) AS total_units,
                SUM(quantity * unit_price) + 1.00
                    AS total_order_value
            FROM public.order_items
        """),
    )

    with pytest.raises(
        RuntimeError,
        match="Final order item totals reconciliation failed",
    ):
        load_order_items(
            clean_postgres_engine,
            *dataset,
            batch_size=2,
        )

    assert fetch_items(clean_postgres_engine) == []

def test_order_item_database_indexes(clean_postgres_engine):
    with clean_postgres_engine.connect() as connection:

        indexes = {
            row["indexname"]: row["indexdef"]
            for row in connection.execute(text("""
                SELECT indexname, indexdef
                FROM pg_indexes
                WHERE schemaname = 'public'
                  AND tablename = 'order_items'
            """)).mappings()
        }

        constraint = connection.execute(text("""
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = 'public.order_items'::regclass
              AND conname = 'uq_order_items_order_product'
              AND contype = 'u'
        """)).scalar_one()

    assert constraint == "UNIQUE (order_id, product_id)"

    assert "order_items_pkey" in indexes

    assert "uq_order_items_order_product" in indexes

    assert (
        "USING btree (order_id, product_id)"
        in indexes["uq_order_items_order_product"]
    )

    assert "idx_order_items_product" in indexes

    assert (
        "USING btree (product_id)"
        in indexes["idx_order_items_product"]
    )


def test_database_rejects_duplicate_order_product_pair(
    clean_postgres_engine,
    dataset,
):
    items, _, _ = dataset

    original_item = items[0]

    duplicate_item = {
        **original_item,
        "order_item_id": "OIT000004",
    }

    insert_existing_items(
        clean_postgres_engine,
        [original_item],
    )

    with pytest.raises(IntegrityError) as error:
        insert_existing_items(
            clean_postgres_engine,
            [duplicate_item],
        )

    assert error.value.orig.sqlstate == "23505"

    assert (
        error.value.orig.diag.constraint_name
        == "uq_order_items_order_product"
    )

    assert fetch_items(clean_postgres_engine) == [
        original_item
    ]


def test_database_accepts_distinct_order_product_pairs(
    clean_postgres_engine,
    dataset,
):
    items, _, _ = dataset

    insert_existing_items(
        clean_postgres_engine,
        items,
    )

    assert fetch_items(clean_postgres_engine) == items