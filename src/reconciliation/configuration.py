from pathlib import Path

import yaml

from ingestion.records import FIELDS, columns as field_types
from source_accounts import TABLES
from reconciliation.normalization import SUPPORTED_TYPES


ROW_CHECKS = {"row_count", "unique_non_null_keys", "key_coverage", "column_equality"}
EXTRA_CHECKS = {
    "order_items": {"order_level_totals", "quantity_total", "monetary_total"},
    "payments": {"order_level_totals", "status_totals", "financial_totals"},
}
VALIDATORS = {
    "order_items": "stored_order_item_validation",
    "payments": "stored_payment_validation",
}
DATASETS = {
    name: {
        "sources": (f"generated_{name}", f"{system}_{name}"),
        "checks": ROW_CHECKS | EXTRA_CHECKS.get(name, set()),
        "business_rules": {
            "initial_snapshot_controls", VALIDATORS.get(name, "stored_record_validation"),
        },
    }
    for system, tables in TABLES.items() for name in tables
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

    if keys != [FIELDS[dataset][0]] or types != field_types(dataset) or nullable:
        label = {"order_items": "order item", "payments": "payment"}.get(dataset, dataset)
        raise ValueError(f"Invalid {label} column contract.")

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
