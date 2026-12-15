from decimal import Decimal

import pytest
from sqlalchemy import text

from reconciliation import extractors
from reconciliation.extractors import (
    extract_order_item_snapshot,
)


@pytest.fixture
def seeded_items(clean_postgres_engine):

    with clean_postgres_engine.begin() as connection:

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
                'PROD00001',
                'SKU001',
                'Test Product',
                80.20,
                TRUE,
                '2025-01-01 00:00:00+00',
                '2025-01-01 00:00:00+00'
            )
        """))

        connection.execute(text("""
            INSERT INTO public.orders (
                order_id,
                customer_id,
                order_date,
                order_status,
                updated_at
            )
            VALUES (
                'ORD000001',
                'CUST00001',
                '2026-01-01 10:00:00+00',
                'DELIVERED',
                '2026-01-03 10:00:00+00'
            )
        """))

        connection.execute(text("""
            INSERT INTO public.order_items (
                order_item_id,
                order_id,
                product_id,
                quantity,
                unit_price
            )
            VALUES (
                'OIT000001',
                'ORD000001',
                'PROD00001',
                2,
                80.21
            )
        """))

    return clean_postgres_engine


def test_extract_order_item_snapshot(seeded_items):

    snapshot = extract_order_item_snapshot(
        seeded_items,
        seed=42,
    )

    assert len(snapshot.orders) == 1
    assert len(snapshot.products) == 1
    assert len(snapshot.expected_items) == 1
    assert len(snapshot.actual_items) == 1

    assert snapshot.expected_items[0][
        "unit_price"
    ] == Decimal("80.20")

    assert snapshot.actual_items == [
        {
            "order_item_id": "OIT000001",
            "order_id": "ORD000001",
            "product_id": "PROD00001",
            "quantity": 2,
            "unit_price": Decimal("80.21"),
        }
    ]

    assert snapshot.actual_order_totals == [
        {
            "order_id": "ORD000001",
            "item_count": 1,
            "total_units": 2,
            "total_value": Decimal("160.42"),
        }
    ]

    assert isinstance(
        snapshot.actual_items[0]["unit_price"],
        Decimal,
    )

    assert isinstance(
        snapshot.actual_order_totals[0]["total_value"],
        Decimal,
    )

    repeated = extract_order_item_snapshot(
        seeded_items,
        seed=42,
    )

    assert repeated == snapshot


def test_empty_actual_dataset(seeded_items):

    with seeded_items.begin() as connection:
        connection.execute(
            text("DELETE FROM public.order_items")
        )

    snapshot = extract_order_item_snapshot(
        seeded_items,
        seed=42,
    )

    assert len(snapshot.expected_items) == 1
    assert snapshot.actual_items == []
    assert snapshot.actual_order_totals == []


def test_extraction_transaction_settings(
    seeded_items,
    monkeypatch,
):

    original = extractors.read_records

    settings = []
    connections = []

    def capture_settings(connection, statement):

        result = connection.execute(text("""
            SELECT
                current_setting('transaction_isolation'),
                current_setting('transaction_read_only'),
                current_setting('TimeZone')
        """)).one()

        settings.append(tuple(result))
        connections.append(connection)

        return original(connection, statement)

    monkeypatch.setattr(
        extractors,
        "read_records",
        capture_settings,
    )

    extract_order_item_snapshot(seeded_items)

    assert settings == [
        ("repeatable read", "on", "UTC")
    ] * 4

    assert len({
        id(connection)
        for connection in connections
    }) == 1


def test_missing_parent_population(
    clean_postgres_engine,
):

    with pytest.raises(ValueError):
        extract_order_item_snapshot(
            clean_postgres_engine
        )


def test_reject_mysql_engine(clean_engine):

    with pytest.raises(
        ValueError,
        match="requires PostgreSQL",
    ):
        extract_order_item_snapshot(clean_engine)

def test_reconciliation_detects_stored_discrepancies(seeded_items):
    from pathlib import Path

    from reconciliation.configuration import load_dataset_config
    from reconciliation.engine import run_reconciliation

    config_path = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "reconciliation"
        / "config"
        / "order_items.yaml"
    )

    config = load_dataset_config(config_path)

    result = run_reconciliation(seeded_items, config)

    assert result["status"] == "FAIL"

    assert result["checks"]["row_count"]["status"] == "PASS"

    assert result["checks"]["column_equality"]["status"] == "FAIL"

    assert (
        result["checks"]["column_equality"]["details"]
        ["changed_columns"]["unit_price"]
        == 1
    )

    assert result["checks"]["order_level_totals"]["status"] == "FAIL"

    assert result["checks"]["stored_order_item_validation"]["status"] == "FAIL"

    assert result["not_run"] == []

def test_quality_can_pass_when_reconciliation_fails(
    seeded_items,
    tmp_path,
):
    from pathlib import Path

    import pandas as pd

    from reconciliation.configuration import load_dataset_config
    from reconciliation.engine import run_reconciliation

    from reconciliation.extractors import (
        extract_order_items_for_quality,
    )

    from validation.expectations.order_items import (
        order_item_expectations,
    )

    from validation.runner import validate_dataframe

    records = extract_order_items_for_quality(
        seeded_items
    )

    frame = pd.DataFrame.from_records(
        records,
        coerce_float=False,
    )

    quality_result, _ = validate_dataframe(
        frame,
        dataset="order_items",
        expectations=order_item_expectations(),
        output_dir=tmp_path,
    )

    config_path = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "reconciliation"
        / "config"
        / "order_items.yaml"
    )

    reconciliation_result = run_reconciliation(
        seeded_items,
        load_dataset_config(config_path),
    )

    assert quality_result.success

    assert reconciliation_result["status"] == "FAIL"

    assert (
        reconciliation_result["checks"]["column_equality"]
        ["details"]["changed_columns"]["unit_price"]
        == 1
    )

def test_quality_extraction_transaction_settings(
    seeded_items,
    monkeypatch,
):
    original = extractors.read_records

    settings = []

    def capture_settings(connection, statement):
        result = connection.execute(text("""
            SELECT
                current_setting('transaction_isolation'),
                current_setting('transaction_read_only'),
                current_setting('TimeZone')
        """)).one()

        settings.append(tuple(result))

        return original(connection, statement)

    monkeypatch.setattr(
        extractors,
        "read_records",
        capture_settings,
    )

    records = extractors.extract_order_items_for_quality(
        seeded_items
    )

    assert len(records) == 1

    assert settings == [
        ("repeatable read", "on", "UTC")
    ]


def test_development_identity_rejects_test_database(
    clean_postgres_engine,
):
    from source_access import (
        DEVELOPMENT_IDENTITY,
        ecommerce_read_snapshot,
    )

    with pytest.raises(
        RuntimeError,
        match="Unexpected database identity",
    ):
        with ecommerce_read_snapshot(
            clean_postgres_engine,
            allowed_identities={DEVELOPMENT_IDENTITY},
        ):
            pytest.fail("Unexpected database was accepted.")