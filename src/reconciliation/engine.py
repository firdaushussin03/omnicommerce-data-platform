from reconciliation.business_rules import (
    initial_snapshot_controls,
    order_item_dataset_totals,
    order_item_totals,
    stored_order_item_validation,
)
from reconciliation.comparisons import compare_records
from reconciliation.configuration import validate_config
from reconciliation.extractors import extract_order_item_snapshot
from reconciliation.normalization import normalize_records


ORDER_TOTAL_TYPES = {
    "order_id": "string",
    "item_count": "integer",
    "total_units": "integer",
    "total_value": "decimal",
}


EXTRACTORS = {
    (
        "generated_order_items",
        "ecommerce_order_items",
    ): extract_order_item_snapshot,
}


def check_result(passed: bool, **details) -> dict:
    """Create a consistent result for an individual check."""

    return {
        "status": "PASS" if passed else "FAIL",
        "details": details,
    }


def finalize_result(config, checks) -> dict:
    """Summarize completed and unexecuted checks."""

    required = config["checks"] + config["business_rules"]

    not_run = [
        name for name in required
        if name not in checks
    ]

    failed = any(
        result["status"] == "FAIL"
        for result in checks.values()
    )

    if not_run and not failed:
        raise RuntimeError("Required checks were not executed.")

    return {
        "dataset": config["dataset"],
        "status": "FAIL" if failed else "PASS",
        "checks": checks,
        "not_run": not_run,
    }


def reconcile_order_items(snapshot, config) -> dict:
    """Execute order item reconciliation on an extracted snapshot."""

    validate_config(config)

    checks = {}

    checks["row_count"] = check_result(
        len(snapshot.expected_items) == len(snapshot.actual_items),
        expected=len(snapshot.expected_items),
        actual=len(snapshot.actual_items),
    )

    # 01. Normalize and compare individual records.

    try:
        expected = normalize_records(
            snapshot.expected_items,
            column_types=config["column_types"],
            nullable_columns=tuple(config["nullable_columns"]),
        )

        actual = normalize_records(
            snapshot.actual_items,
            column_types=config["column_types"],
            nullable_columns=tuple(config["nullable_columns"]),
        )

    except ValueError as error:
        checks["input_contract"] = check_result(
            False,
            reason=str(error),
        )

        return finalize_result(config, checks)

    try:
        records = compare_records(
            expected,
            actual,
            key_columns=config["key_columns"],
            compare_columns=config["compare_columns"],
            nullable_columns=tuple(config["nullable_columns"]),
        )

    except ValueError as error:
        checks["input_contract"] = check_result(
            False,
            reason=str(error),
        )

        return finalize_result(config, checks)

    checks["unique_non_null_keys"] = check_result(True)

    checks["key_coverage"] = check_result(
        records["missing"] == 0
        and records["unexpected"] == 0,
        missing=records["missing"],
        unexpected=records["unexpected"],
        missing_sample=records["samples"]["missing"],
        unexpected_sample=records["samples"]["unexpected"],
    )

    checks["column_equality"] = check_result(
        records["modified"] == 0,
        identical=records["identical"],
        modified=records["modified"],
        changed_columns=records["changed_columns"],
        modified_sample=records["samples"]["modified"],
    )

    # 02. Compare independently calculated financial totals.

    expected_orders = order_item_totals(expected)

    try:
        actual_orders = normalize_records(
            snapshot.actual_order_totals,
            column_types=ORDER_TOTAL_TYPES,
        )

        orders = compare_records(
            expected_orders,
            actual_orders,
            key_columns=["order_id"],
            compare_columns=[
                "item_count",
                "total_units",
                "total_value",
            ],
        )

    except ValueError as error:
        checks["order_level_totals"] = check_result(
            False,
            reason=str(error),
        )

        return finalize_result(config, checks)

    checks["order_level_totals"] = check_result(
        orders["matches"],
        **orders,
    )

    expected_totals = order_item_dataset_totals(expected_orders)
    actual_totals = order_item_dataset_totals(actual_orders)

    checks["quantity_total"] = check_result(
        expected_totals["total_units"]
        == actual_totals["total_units"],
        expected=expected_totals["total_units"],
        actual=actual_totals["total_units"],
    )

    checks["monetary_total"] = check_result(
        expected_totals["total_value"]
        == actual_totals["total_value"],
        expected=expected_totals["total_value"],
        actual=actual_totals["total_value"],
    )

    # 03. Execute dataset-specific business rules.

    controls = initial_snapshot_controls(
        snapshot,
        expected_totals,
        actual_totals,
    )

    checks["initial_snapshot_controls"] = check_result(
        controls["matches"],
        **controls,
    )

    try:
        stored_order_item_validation(snapshot)

    except ValueError as error:
        checks["stored_order_item_validation"] = check_result(
            False,
            reason=str(error),
        )

    else:
        checks["stored_order_item_validation"] = check_result(
            True
        )

    return finalize_result(config, checks)


EVALUATORS = {
    "order_items": reconcile_order_items,
}


def run_reconciliation(engine, config) -> dict:
    """Load the configured sources and execute reconciliation."""

    validate_config(config)

    sources = (
        config["expected_source"],
        config["actual_source"],
    )

    extractor = EXTRACTORS[sources]
    evaluator = EVALUATORS[config["dataset"]]

    snapshot = extractor(engine)

    return evaluator(snapshot, config)