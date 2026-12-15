from decimal import Decimal

import pandas as pd
import pytest

from reconciliation.comparisons import compare_records


@pytest.fixture
def expected():
    return pd.DataFrame({
        "order_item_id": ["OIT000001", "OIT000002", "OIT000003"],
        "quantity": [1, 1, 1],
        "unit_price": [
            Decimal("80.20"),
            Decimal("543.88"),
            Decimal("73.72"),
        ],
    })


def compare(expected, actual, **kwargs):
    return compare_records(
        expected,
        actual,
        key_columns=["order_item_id"],
        compare_columns=["quantity", "unit_price"],
        **kwargs,
    )


def test_identical_records(expected):
    result = compare(expected, expected.copy())

    assert result["matches"] is True
    assert result["identical"] == 3
    assert result["modified"] == 0


def test_different_row_order(expected):
    actual = expected.iloc[::-1]

    assert compare(expected, actual)["matches"] is True


def test_mixed_discrepancies(expected):
    actual = pd.DataFrame({
        "order_item_id": ["OIT000001", "OIT000002", "OIT000004"],
        "quantity": [1, 2, 1],
        "unit_price": [
            Decimal("80.20"),
            Decimal("543.89"),
            Decimal("29.26"),
        ],
    })

    result = compare(expected, actual)

    assert result["matches"] is False
    assert result["identical"] == 1
    assert result["modified"] == 1
    assert result["missing"] == 1
    assert result["unexpected"] == 1

    assert result["changed_columns"] == {
        "quantity": 1,
        "unit_price": 1,
    }

    assert result["samples"]["missing"] == [
        {"order_item_id": "OIT000003"}
    ]

    assert result["samples"]["unexpected"] == [
        {"order_item_id": "OIT000004"}
    ]

    assert result["samples"]["modified"] == [
        {
            "order_item_id": "OIT000002",
            "changed_columns": ["quantity", "unit_price"],
        }
    ]


@pytest.mark.parametrize("side", ["expected", "actual"])
def test_duplicate_keys(expected, side):
    duplicate = pd.concat(
        [expected, expected.iloc[[0]]],
        ignore_index=True,
    )

    with pytest.raises(ValueError, match="duplicate key"):
        if side == "expected":
            compare(duplicate, expected)
        else:
            compare(expected, duplicate)


@pytest.mark.parametrize("side", ["expected", "actual"])
def test_null_keys(expected, side):
    invalid = expected.copy()
    invalid.loc[0, "order_item_id"] = None

    with pytest.raises(ValueError, match="null in required column"):
        if side == "expected":
            compare(invalid, expected)
        else:
            compare(expected, invalid)


def test_required_column_cannot_be_null(expected):
    actual = expected.copy()
    actual.loc[0, "unit_price"] = None

    with pytest.raises(ValueError, match="null in required column"):
        compare(expected, actual)


def test_nullable_column_comparison(expected):
    expected.loc[0, "unit_price"] = None

    actual = expected.copy()
    actual.loc[1, "unit_price"] = None

    result = compare(
        expected,
        actual,
        nullable_columns=("unit_price",),
    )

    assert result["identical"] == 2
    assert result["modified"] == 1


def test_missing_column(expected):
    actual = expected.drop(columns=["unit_price"])

    with pytest.raises(ValueError, match="schema mismatch"):
        compare(expected, actual)


def test_unexpected_column(expected):
    actual = expected.assign(extra_column="unexpected")

    with pytest.raises(ValueError, match="schema mismatch"):
        compare(expected, actual)


def test_one_sen_difference(expected):
    actual = expected.copy()
    actual.loc[0, "unit_price"] = Decimal("80.21")

    result = compare(expected, actual)

    assert result["modified"] == 1
    assert result["changed_columns"]["quantity"] == 0
    assert result["changed_columns"]["unit_price"] == 1


def test_composite_keys():
    expected = pd.DataFrame({
        "order_id": ["ORD001", "ORD001"],
        "product_id": ["PROD001", "PROD002"],
        "quantity": [1, 2],
    })

    actual = expected.iloc[::-1]

    result = compare_records(
        expected,
        actual,
        key_columns=["order_id", "product_id"],
        compare_columns=["quantity"],
    )

    assert result["matches"] is True
    assert result["identical"] == 2


def test_both_datasets_empty(expected):
    empty = expected.iloc[:0]

    result = compare(empty, empty)

    assert result["matches"] is True
    assert result["identical"] == 0


def test_actual_dataset_empty(expected):
    actual = expected.iloc[:0]

    result = compare(expected, actual)

    assert result["matches"] is False
    assert result["missing"] == 3


def test_large_integer_precision():
    expected = pd.DataFrame({
        "id": ["001", "002"],
        "value": [2**53 + 1, 10],
    })

    actual = pd.DataFrame({
        "id": ["001", "003"],
        "value": [2**53, 10],
    })

    result = compare_records(
        expected,
        actual,
        key_columns=["id"],
        compare_columns=["value"],
    )

    assert result["modified"] == 1
    assert result["missing"] == 1
    assert result["unexpected"] == 1