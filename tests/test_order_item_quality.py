from decimal import Decimal

import pandas as pd
import pytest

from validation.expectations.order_items import (
    order_item_expectations,
)
from validation.runner import validate_dataframe


@pytest.fixture
def valid_items():
    return pd.DataFrame({
        "order_item_id": [
            "OIT000001",
            "OIT000002",
            "OIT000003",
        ],
        "order_id": [
            "ORD000001",
            "ORD000001",
            "ORD000002",
        ],
        "product_id": [
            "PROD00001",
            "PROD00002",
            "PROD00003",
        ],
        "quantity": [1, 2, 4],
        "unit_price": [
            Decimal("80.20"),
            Decimal("100.00"),
            Decimal("50.00"),
        ],
    })


def validate(frame, tmp_path):
    return validate_dataframe(
        frame,
        dataset="order_items",
        expectations=order_item_expectations(),
        output_dir=tmp_path,
    )


def test_valid_order_items(valid_items, tmp_path):
    result, docs_path = validate(
        valid_items,
        tmp_path,
    )

    assert result.success

    assert result.statistics[
        "evaluated_expectations"
    ] == 10

    assert result.statistics[
        "successful_expectations"
    ] == 10

    assert docs_path.is_file()


def test_invalid_order_items(valid_items, tmp_path):
    actual = valid_items.copy()

    actual.loc[1, "order_item_id"] = "OIT000001"
    actual.loc[1, "product_id"] = None
    actual.loc[1, "quantity"] = 0
    actual.loc[1, "unit_price"] = Decimal("-0.01")

    result, docs_path = validate(
        actual,
        tmp_path,
    )

    assert not result.success

    assert result.statistics[
        "unsuccessful_expectations"
    ] == 4

    failures = {
        (
            check.expectation_config.type,
            check.expectation_config.kwargs.get("column"),
        )
        for check in result.results
        if not check.success
    }

    assert failures == {
        (
            "expect_column_values_to_be_unique",
            "order_item_id",
        ),
        (
            "expect_column_values_to_not_be_null",
            "product_id",
        ),
        (
            "expect_column_values_to_be_between",
            "quantity",
        ),
        (
            "expect_column_values_to_be_between",
            "unit_price",
        ),
    }

    assert docs_path.is_file()


def test_unexpected_column(valid_items, tmp_path):
    actual = valid_items.assign(
        unexpected_column="invalid"
    )

    result, _ = validate(actual, tmp_path)

    assert not result.success

    assert any(
        not check.success
        and check.expectation_config.type
        == "expect_table_columns_to_match_set"
        for check in result.results
    )


def test_empty_dataset(valid_items, tmp_path):
    actual = valid_items.iloc[:0]

    result, _ = validate(actual, tmp_path)

    assert not result.success

    assert any(
        not check.success
        and check.expectation_config.type
        == "expect_table_row_count_to_be_between"
        for check in result.results
    )