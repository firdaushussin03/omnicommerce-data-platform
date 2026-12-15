from decimal import Decimal, Inexact

import pandas as pd
import pytest

from reconciliation.business_rules import (
    order_item_dataset_totals,
    order_item_totals,
)
from reconciliation.comparisons import (
    compare_records,
    group_totals,
)
from reconciliation.normalization import normalize_records


@pytest.fixture
def items():
    return normalize_records(
        [
            {
                "order_id": "ORD000001",
                "quantity": 1,
                "unit_price": Decimal("80.20"),
            },
            {
                "order_id": "ORD000001",
                "quantity": 1,
                "unit_price": Decimal("543.88"),
            },
            {
                "order_id": "ORD000001",
                "quantity": 1,
                "unit_price": Decimal("73.72"),
            },
            {
                "order_id": "ORD000002",
                "quantity": 2,
                "unit_price": Decimal("10.00"),
            },
        ],
        column_types={
            "order_id": "string",
            "quantity": "integer",
            "unit_price": "decimal",
        },
    )


def compare_totals(expected, actual):
    return compare_records(
        expected,
        actual,
        key_columns=["order_id"],
        compare_columns=[
            "item_count",
            "total_units",
            "total_value",
        ],
    )


def test_order_totals(items):
    result = order_item_totals(items)

    assert result.to_dict("records") == [
        {
            "order_id": "ORD000001",
            "item_count": 3,
            "total_units": 3,
            "total_value": Decimal("697.80"),
        },
        {
            "order_id": "ORD000002",
            "item_count": 1,
            "total_units": 2,
            "total_value": Decimal("20.00"),
        },
    ]

    assert isinstance(
        result.iloc[0]["total_value"],
        Decimal,
    )

    assert "line_value" not in items.columns


def test_dataset_totals(items):
    result = order_item_dataset_totals(
        order_item_totals(items)
    )

    assert result == {
        "total_orders": 2,
        "total_items": 4,
        "total_units": 5,
        "total_value": Decimal("717.80"),
    }


def test_offsetting_financial_discrepancies(items):
    actual = items.copy()

    actual.loc[0, "unit_price"] = Decimal("80.22")
    actual.loc[3, "unit_price"] = Decimal("9.99")

    expected_totals = order_item_totals(items)
    actual_totals = order_item_totals(actual)

    assert (
        order_item_dataset_totals(expected_totals)
        == order_item_dataset_totals(actual_totals)
    )

    result = compare_totals(
        expected_totals,
        actual_totals,
    )

    assert result["matches"] is False
    assert result["modified"] == 2
    assert result["changed_columns"]["total_value"] == 2


def test_missing_and_unexpected_orders(items):
    actual = items.copy()
    actual.loc[3, "order_id"] = "ORD000003"

    expected_totals = order_item_totals(items)
    actual_totals = order_item_totals(actual)

    result = compare_totals(
        expected_totals,
        actual_totals,
    )

    assert result["matches"] is False
    assert result["identical"] == 1
    assert result["missing"] == 1
    assert result["unexpected"] == 1


def test_empty_dataset(items):
    result = order_item_totals(items.iloc[:0])

    assert result.empty

    assert result.columns.tolist() == [
        "order_id",
        "item_count",
        "total_units",
        "total_value",
    ]

    assert order_item_dataset_totals(result) == {
        "total_orders": 0,
        "total_items": 0,
        "total_units": 0,
        "total_value": Decimal("0.00"),
    }


def test_generic_composite_grouping():
    frame = pd.DataFrame({
        "warehouse_id": ["WH001", "WH001", "WH002"],
        "product_id": ["PROD001", "PROD001", "PROD001"],
        "stock_quantity": [2**53 + 1, 1, 5],
    })

    result = group_totals(
        frame,
        key_columns=["warehouse_id", "product_id"],
        sum_columns=["stock_quantity"],
    )

    assert result.to_dict("records") == [
        {
            "warehouse_id": "WH001",
            "product_id": "PROD001",
            "row_count": 2,
            "stock_quantity": 2**53 + 2,
        },
        {
            "warehouse_id": "WH002",
            "product_id": "PROD001",
            "row_count": 1,
            "stock_quantity": 5,
        },
    ]


@pytest.mark.parametrize("column", [
    "order_id",
    "quantity",
    "unit_price",
])
def test_null_aggregate_input(items, column):
    items.loc[0, column] = None

    with pytest.raises(ValueError, match="Null"):
        order_item_totals(items)


def test_inexact_decimal_rejected():
    frame = pd.DataFrame({
        "id": ["001", "001"],
        "amount": [
            Decimal("1E40"),
            Decimal("0.01"),
        ],
    })

    with pytest.raises(Inexact):
        group_totals(
            frame,
            key_columns=["id"],
            sum_columns=["amount"],
        )