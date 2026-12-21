from pathlib import Path

import yaml

from reconciliation.normalization import SUPPORTED_TYPES


DATASETS = {
    "payments": {
        "sources": ("generated_payments", "ecommerce_payments"),
        "checks": {
            "row_count",
            "unique_non_null_keys",
            "key_coverage",
            "column_equality",
            "order_level_totals",
            "status_totals",
            "financial_totals",
        },
        "business_rules": {
            "initial_snapshot_controls",
            "stored_payment_validation",
        },
    },
    "order_items": {
        "sources": (
            "generated_order_items",
            "ecommerce_order_items",
        ),
        "checks": {
            "row_count",
            "unique_non_null_keys",
            "key_coverage",
            "column_equality",
            "quantity_total",
            "monetary_total",
            "order_level_totals",
        },
        "business_rules": {
            "initial_snapshot_controls",
            "stored_order_item_validation",
        },
    },
}


REQUIRED_FIELDS = {
    "dataset",
    "expected_source",
    "actual_source",
    "key_columns",
    "compare_columns",
    "column_types",
    "nullable_columns",
    "checks",
    "business_rules",
    "money_policy",
}


class UniqueKeyLoader(yaml.SafeLoader):
    """Reject duplicate YAML mapping keys."""

    def construct_mapping(self, node, deep=False):
        seen = set()

        for key_node, _ in node.value:
            key = self.construct_object(
                key_node,
                deep=deep,
            )

            if not isinstance(key, str) or key in seen:
                raise ValueError(
                    "Duplicate or invalid YAML mapping key."
                )

            seen.add(key)

        return super().construct_mapping(
            node,
            deep=deep,
        )


def require_names(config, field, *, allow_empty=False):
    """Validate a configuration field containing names."""

    names = config[field]

    if (
        not isinstance(names, list)
        or (not names and not allow_empty)
        or any(
            not isinstance(name, str) or not name.strip()
            for name in names
        )
        or len(set(names)) != len(names)
    ):
        raise ValueError(f"Invalid {field}.")

    return names


def validate_config(config: dict) -> dict:
    """Validate a supported reconciliation definition."""

    if (
        not isinstance(config, dict)
        or set(config) != REQUIRED_FIELDS
    ):
        raise ValueError("Invalid configuration fields.")

    dataset = config["dataset"]

    if (
        not isinstance(dataset, str)
        or dataset not in DATASETS
    ):
        raise ValueError("Unsupported dataset.")

    contract = DATASETS[dataset]

    if (
        config["expected_source"],
        config["actual_source"],
    ) != contract["sources"]:
        raise ValueError("Invalid source names.")

    keys = require_names(config, "key_columns")

    columns = require_names(config, "compare_columns")

    nullable = require_names(
        config,
        "nullable_columns",
        allow_empty=True,
    )

    selected = keys + columns

    if len(set(selected)) != len(selected):
        raise ValueError(
            "Overlapping key and comparison columns."
        )

    if any(
        name in {"_merge", "changed_columns"}
        or name.endswith(("_expected", "_actual"))
        for name in selected
    ):
        raise ValueError(
            "Reserved comparison column name."
        )

    types = config["column_types"]

    if (
        not isinstance(types, dict)
        or set(types) != set(selected)
        or any(
            not isinstance(value, str)
            or value not in SUPPORTED_TYPES
            for value in types.values()
        )
    ):
        raise ValueError("Invalid column_types.")

    if not set(nullable) <= set(columns):
        raise ValueError("Invalid nullable_columns.")

    for field in ("checks", "business_rules"):
        if set(require_names(config, field)) != contract[field]:
            raise ValueError(
                f"Unknown or missing required {field}."
            )

    if config["money_policy"] != "exact_decimal":
        raise ValueError("Unsupported money_policy.")

    if dataset == "order_items":
        required_types = {
            "order_item_id": "string",
            "order_id": "string",
            "product_id": "string",
            "quantity": "integer",
            "unit_price": "decimal",
        }

        if (
            keys != ["order_item_id"]
            or types != required_types
            or nullable
        ):
            raise ValueError("Invalid order item column contract.")

    if dataset == "payments":
        required_types = {
            "payment_id": "string",
            "order_id": "string",
            "amount": "decimal",
            "payment_method": "string",
            "payment_status": "string",
            "created_at": "timestamp",
            "updated_at": "timestamp",
        }
        if keys != ["payment_id"] or types != required_types or nullable:
            raise ValueError("Invalid payment column contract.")

    return config


def load_dataset_config(path: str | Path) -> dict:
    """Read a YAML file and validate its configuration."""

    with Path(path).open(encoding="utf-8") as file:
        try:
            config = yaml.load(
                file,
                Loader=UniqueKeyLoader,
            )

        except yaml.YAMLError as error:
            raise ValueError(
                "Invalid YAML configuration."
            ) from error

    return validate_config(config)
