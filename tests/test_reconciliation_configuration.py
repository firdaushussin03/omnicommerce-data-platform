from pathlib import Path

import pytest

from reconciliation.configuration import (
    load_dataset_config,
    validate_config,
)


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


def test_load_order_items(config):
    assert config["dataset"] == "order_items"

    assert config["column_types"]["unit_price"] == "decimal"

    assert config["key_columns"] == ["order_item_id"]

    assert "order_level_totals" in config["checks"]


@pytest.mark.parametrize(
    "field,value,message",
    [
        (
            "dataset",
            "unregistered_dataset",
            "Unsupported dataset",
        ),
        (
            "expected_source",
            "unregistered_source",
            "Invalid source names",
        ),
        (
            "actual_source",
            "SELECT * FROM payments",
            "Invalid source names",
        ),
        (
            "key_columns",
            [],
            "Invalid key_columns",
        ),
        (
            "key_columns",
            "order_item_id",
            "Invalid key_columns",
        ),
        (
            "compare_columns",
            ["quantity", "quantity"],
            "Invalid compare_columns",
        ),
        (
            "compare_columns",
            ["order_item_id", "quantity"],
            "Overlapping",
        ),
        (
            "compare_columns",
            ["_merge"],
            "Reserved",
        ),
        (
            "column_types",
            {"unit_price": "float"},
            "Invalid column_types",
        ),
        (
            "nullable_columns",
            ["order_item_id"],
            "Invalid nullable_columns",
        ),
        (
            "checks",
            ["row_count"],
            "missing required checks",
        ),
        (
            "checks",
            ["unknown_check"],
            "missing required checks",
        ),
        (
            "business_rules",
            [],
            "Invalid business_rules",
        ),
        (
            "money_policy",
            "float",
            "Unsupported money_policy",
        ),
    ],
)
def test_invalid_config(config, field, value, message):
    config[field] = value

    with pytest.raises(ValueError, match=message):
        validate_config(config)


def test_missing_field(config):
    config.pop("column_types")

    with pytest.raises(
        ValueError,
        match="Invalid configuration fields",
    ):
        validate_config(config)


def test_unknown_field(config):
    config["password"] = "placeholder"

    with pytest.raises(
        ValueError,
        match="Invalid configuration fields",
    ):
        validate_config(config)


@pytest.mark.parametrize(
    "content,message",
    [
        (
            "dataset: [",
            "Invalid YAML configuration",
        ),
        (
            "!!python/object/apply:builtins.str [123]",
            "Invalid YAML configuration",
        ),
        (
            "dataset: order_items\ndataset: payments\n",
            "Duplicate or invalid YAML mapping key",
        ),
        (
            "- order_items\n",
            "Invalid configuration fields",
        ),
    ],
)
def test_invalid_yaml(tmp_path, content, message):
    path = tmp_path / "invalid.yaml"

    path.write_text(
        content,
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=message):
        load_dataset_config(path)


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_dataset_config(
            tmp_path / "missing.yaml"
        )

def test_required_comparison_column_cannot_be_removed(config):
    config["compare_columns"].remove("unit_price")
    config["column_types"].pop("unit_price")

    with pytest.raises(
        ValueError,
        match="Invalid order item column contract",
    ):
        validate_config(config)


def test_incorrect_money_type(config):
    config["column_types"]["unit_price"] = "integer"

    with pytest.raises(
        ValueError,
        match="Invalid order item column contract",
    ):
        validate_config(config)


def test_required_column_cannot_be_nullable(config):
    config["nullable_columns"] = ["unit_price"]

    with pytest.raises(
        ValueError,
        match="Invalid order item column contract",
    ):
        validate_config(config)


def test_incorrect_order_item_key(config):
    config["key_columns"] = ["order_id"]

    config["compare_columns"] = [
        "order_item_id",
        "product_id",
        "quantity",
        "unit_price",
    ]

    with pytest.raises(
        ValueError,
        match="Invalid order item column contract",
    ):
        validate_config(config)
