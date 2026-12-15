from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from reconciliation import business_rules
from reconciliation.configuration import load_dataset_config
from reconciliation.engine import (
    EXTRACTORS,
    reconcile_order_items,
    run_reconciliation,
)
from reconciliation.extractors import OrderItemSnapshot


CONFIG_PATH = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "reconciliation"
    / "config"
    / "order_items.yaml"
)


@pytest.fixture
def config():
    return load_dataset_config(CONFIG_PATH)


@pytest.fixture
def snapshot(monkeypatch):

    item = {
        "order_item_id": "OIT000001",
        "order_id": "ORD000001",
        "product_id": "PROD00001",
        "quantity": 1,
        "unit_price": Decimal("80.20"),
    }

    monkeypatch.setattr(
        business_rules,
        "INITIAL_ORDER_ITEM_CONTROLS",
        {
            "parent_orders": 1,
            "parent_products": 1,
            "item_rows": 1,
            "total_orders": 1,
            "total_items": 1,
            "total_units": 1,
            "total_value": Decimal("80.20"),
        },
    )

    return OrderItemSnapshot(
        orders=[
            {
                "order_id": "ORD000001",
                "order_date": datetime(
                    2026, 1, 1, tzinfo=timezone.utc
                ),
            }
        ],
        products=[
            {
                "product_id": "PROD00001",
                "unit_price": Decimal("80.20"),
                "is_active": True,
                "created_at": datetime(
                    2025, 1, 1, tzinfo=timezone.utc
                ),
            }
        ],
        expected_items=[item.copy()],
        actual_items=[item.copy()],
        actual_order_totals=[
            {
                "order_id": "ORD000001",
                "item_count": 1,
                "total_units": 1,
                "total_value": Decimal("80.20"),
            }
        ],
    )


def test_matching_snapshot(snapshot, config):
    result = reconcile_order_items(snapshot, config)

    assert result["status"] == "PASS"
    assert len(result["checks"]) == 9
    assert result["not_run"] == []

    assert all(
        check["status"] == "PASS"
        for check in result["checks"].values()
    )


def test_wrong_price(snapshot, config):
    snapshot.actual_items[0]["unit_price"] = Decimal("80.21")
    snapshot.actual_order_totals[0]["total_value"] = Decimal("80.21")

    result = reconcile_order_items(snapshot, config)

    assert result["status"] == "FAIL"
    assert result["checks"]["row_count"]["status"] == "PASS"
    assert result["checks"]["key_coverage"]["status"] == "PASS"

    for name in (
        "column_equality",
        "monetary_total",
        "order_level_totals",
        "initial_snapshot_controls",
        "stored_order_item_validation",
    ):
        assert result["checks"][name]["status"] == "FAIL"


def test_missing_items(snapshot, config):
    snapshot.actual_items = []
    snapshot.actual_order_totals = []

    result = reconcile_order_items(snapshot, config)

    assert result["status"] == "FAIL"
    assert result["checks"]["row_count"]["status"] == "FAIL"
    assert result["checks"]["key_coverage"]["details"]["missing"] == 1


def test_duplicate_keys(snapshot, config):
    snapshot.actual_items.append(
        snapshot.actual_items[0].copy()
    )

    result = reconcile_order_items(snapshot, config)

    assert result["status"] == "FAIL"
    assert result["checks"]["input_contract"]["status"] == "FAIL"
    assert "column_equality" in result["not_run"]
    assert "monetary_total" in result["not_run"]


def test_invalid_money(snapshot, config):
    snapshot.actual_items[0]["unit_price"] = 80.20

    result = reconcile_order_items(snapshot, config)

    assert result["status"] == "FAIL"
    assert result["checks"]["input_contract"]["status"] == "FAIL"
    assert "monetary_total" in result["not_run"]


def test_incorrect_sql_total(snapshot, config):
    snapshot.actual_order_totals[0]["total_value"] = Decimal("80.21")

    result = reconcile_order_items(snapshot, config)

    assert result["status"] == "FAIL"
    assert result["checks"]["column_equality"]["status"] == "PASS"
    assert result["checks"]["order_level_totals"]["status"] == "FAIL"
    assert result["checks"]["monetary_total"]["status"] == "FAIL"


def test_initial_snapshot_controls(snapshot, config, monkeypatch):
    controls = {
        **business_rules.INITIAL_ORDER_ITEM_CONTROLS,
        "parent_orders": 2,
    }

    monkeypatch.setattr(
        business_rules,
        "INITIAL_ORDER_ITEM_CONTROLS",
        controls,
    )

    result = reconcile_order_items(snapshot, config)

    assert result["status"] == "FAIL"
    assert result["checks"]["column_equality"]["status"] == "PASS"
    assert result["checks"]["initial_snapshot_controls"]["status"] == "FAIL"


def test_extraction_error_propagates(config, monkeypatch):

    def failed_extraction(engine):
        raise ConnectionError("Database unavailable.")

    monkeypatch.setitem(
        EXTRACTORS,
        (
            "generated_order_items",
            "ecommerce_order_items",
        ),
        failed_extraction,
    )

    with pytest.raises(ConnectionError, match="Database unavailable"):
        run_reconciliation(object(), config)