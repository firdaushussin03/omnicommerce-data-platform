from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pandas as pd
import pytest

from reconciliation.comparisons import compare_records
from reconciliation.normalization import normalize_records


def test_preserve_exact_values():
    records = [{
        "id": "00001",
        "quantity": 2**53 + 1,
        "price": Decimal("80.20"),
        "active": True,
    }]

    result = normalize_records(
        records,
        column_types={
            "id": "string",
            "quantity": "integer",
            "price": "decimal",
            "active": "boolean",
        },
    )

    row = result.iloc[0]

    assert row["id"] == "00001"
    assert row["quantity"] == 9007199254740993
    assert type(row["quantity"]) is int
    assert row["price"] == Decimal("80.20")
    assert isinstance(row["price"], Decimal)
    assert row["active"] is True


def test_empty_dataset():
    result = normalize_records(
        [],
        column_types={
            "id": "string",
            "quantity": "integer",
        },
    )

    assert result.empty
    assert result.columns.tolist() == ["id", "quantity"]


def test_nullable_integer_preserves_precision():
    result = normalize_records(
        [
            {"quantity": 2**53 + 1},
            {"quantity": None},
        ],
        column_types={"quantity": "integer"},
        nullable_columns=("quantity",),
    )

    assert result.iloc[0]["quantity"] == 2**53 + 1
    assert result.iloc[1]["quantity"] is None


def test_equivalent_timestamps_match():
    malaysia = timezone(timedelta(hours=8))

    expected = normalize_records(
        [{
            "id": "001",
            "created_at": datetime(
                2026, 11, 30, 18, tzinfo=malaysia
            ),
        }],
        column_types={
            "id": "string",
            "created_at": "timestamp",
        },
    )

    actual = normalize_records(
        [{
            "id": "001",
            "created_at": datetime(
                2026, 11, 30, 10, tzinfo=timezone.utc
            ),
        }],
        column_types={
            "id": "string",
            "created_at": "timestamp",
        },
    )

    result = compare_records(
        expected,
        actual,
        key_columns=["id"],
        compare_columns=["created_at"],
    )

    assert result["matches"] is True

    assert expected.iloc[0]["created_at"].tzinfo == timezone.utc


@pytest.mark.parametrize("record", [
    {},
    {"id": "001", "extra": "unexpected"},
])
def test_schema_mismatch(record):
    with pytest.raises(ValueError, match="schema mismatch"):
        normalize_records(
            [record],
            column_types={"id": "string"},
        )


@pytest.mark.parametrize("data_type,value", [
    ("string", 123),
    ("integer", "2"),
    ("integer", 2.0),
    ("integer", True),
    ("decimal", 80.20),
    ("decimal", "80.20"),
    ("decimal", Decimal("NaN")),
    ("decimal", Decimal("Infinity")),
    ("timestamp", datetime(2026, 11, 30)),
    ("timestamp", "2026-11-30"),
    ("boolean", 1),
])
def test_invalid_values(data_type, value):
    with pytest.raises(ValueError, match=f"Invalid {data_type}"):
        normalize_records(
            [{"value": value}],
            column_types={"value": data_type},
        )


@pytest.mark.parametrize("value", [
    None,
    pd.NA,
    pd.NaT,
])
def test_prohibited_null(value):
    with pytest.raises(ValueError, match="prohibited null"):
        normalize_records(
            [{"id": value}],
            column_types={"id": "string"},
        )


def test_unsupported_type():
    with pytest.raises(ValueError, match="Unsupported column type"):
        normalize_records(
            [],
            column_types={"price": "float"},
        )


def test_unknown_nullable_column():
    with pytest.raises(ValueError, match="Unknown nullable column"):
        normalize_records(
            [],
            column_types={"id": "string"},
            nullable_columns=("price",),
        )