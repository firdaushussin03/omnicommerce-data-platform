from reconciliation import payment_rules, seed_sources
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
from reconciliation.payment_snapshot import extract_payment_snapshot
from validate_payments import validate_payments


ORDER_TOTAL_TYPES = {
    "order_id": "string",
    "item_count": "integer",
    "total_units": "integer",
    "total_value": "decimal",
}


EXTRACTORS = {
    ("generated_payments", "ecommerce_payments"): extract_payment_snapshot,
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


def _compare_rows(expected_rows, actual_rows, config, checks):
    """Apply the shared contract, count, key and field checks to each dataset."""
    checks["row_count"] = check_result(
        len(expected_rows) == len(actual_rows),
        expected=len(expected_rows),
        actual=len(actual_rows),
    )
    nullable = tuple(config["nullable_columns"])
    types = config["column_types"]
    try:
        expected = normalize_records(
            expected_rows, column_types=types, nullable_columns=nullable
        )
        actual = normalize_records(
            actual_rows, column_types=types, nullable_columns=nullable
        )
        records = compare_records(
            expected,
            actual,
            key_columns=config["key_columns"],
            compare_columns=config["compare_columns"],
            nullable_columns=nullable,
        )
    except ValueError as error:
        checks["input_contract"] = check_result(False, reason=str(error))
        return None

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
        compared=records["identical"] + records["modified"],
        identical=records["identical"],
        modified=records["modified"],
        changed_columns=records["changed_columns"],
        modified_sample=records["samples"]["modified"],
    )

    return expected, actual


def _compare_order_totals(expected, stored, types, checks):
    """Match Pandas totals against the independent grouped SQL result."""
    try:
        actual = normalize_records(stored, column_types=types)
        orders = compare_records(
            expected, actual, key_columns=["order_id"],
            compare_columns=[name for name in types if name != "order_id"],
        )
    except ValueError as error:
        checks["order_level_totals"] = check_result(False, reason=str(error))
        return None

    checks["order_level_totals"] = check_result(orders["matches"], **orders)
    return actual


def reconcile_order_items(snapshot, config) -> dict:
    """Execute order item reconciliation on an extracted snapshot."""
    validate_config(config)
    checks = {}
    frames = _compare_rows(snapshot.expected_items, snapshot.actual_items, config, checks)
    if frames is None:
        return finalize_result(config, checks)

    expected_orders = order_item_totals(frames[0])
    actual_orders = _compare_order_totals(
        expected_orders, snapshot.actual_order_totals, ORDER_TOTAL_TYPES, checks
    )
    if actual_orders is None:
        return finalize_result(config, checks)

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


def reconcile_payments(snapshot, config) -> dict:
    """Compare the initial seed, including unsuccessful and refunded attempts."""
    validate_config(config)
    checks = {}
    frames = _compare_rows(
        snapshot.expected_payments, snapshot.actual_payments, config, checks
    )
    if frames is None:
        return finalize_result(config, checks)

    expected, actual = frames
    _compare_order_totals(
        payment_rules.payment_order_totals(expected),
        snapshot.actual_order_totals,
        payment_rules.ORDER_PAYMENT_TYPES,
        checks,
    )

    # These checks use raw attempts, so they can run even if SQL totals are bad.
    parent_count = len(snapshot.references)
    generated = payment_rules.payment_controls(expected, parent_count)
    stored = payment_rules.payment_controls(actual, parent_count)
    left = generated["statuses"]
    right = stored["statuses"]
    checks["status_totals"] = check_result(left == right, expected=left, actual=right)

    expected_cash = payment_rules.financial_totals(left)
    stored_cash = payment_rules.financial_totals(right)
    checks["financial_totals"] = check_result(
        expected_cash == stored_cash,
        expected=expected_cash,
        actual=stored_cash,
        net_paid_difference=expected_cash["net_paid"] - stored_cash["net_paid"],
    )

    baseline = payment_rules.INITIAL_PAYMENT_CONTROLS
    checks["initial_snapshot_controls"] = check_result(
        generated == stored == baseline,
        baseline=baseline,
        generated=generated,
        stored=stored,
    )
    try:
        validate_payments(snapshot.actual_payments, snapshot.references)
    except ValueError as error:
        checks["stored_payment_validation"] = check_result(False, reason=str(error))
    else:
        checks["stored_payment_validation"] = check_result(True)

    return finalize_result(config, checks)


def reconcile_seed(snapshot, config):
    """Compare an initial seed and run the corresponding stored business checks."""
    validate_config(config)
    name = config["dataset"]
    if snapshot.dataset != name or name not in seed_sources.BASELINES:
        raise ValueError("Snapshot and configuration differ.")
    count = seed_sources.BASELINES[name]
    generated, stored = len(snapshot.expected), len(snapshot.actual)
    checks = {
        "initial_snapshot_controls": check_result(
            generated == stored == count, baseline=count, generated=generated, stored=stored,
        )
    }
    if _compare_rows(snapshot.expected, snapshot.actual, config, checks) is not None:
        try:
            seed_sources.validate_stored(snapshot)
        except (ValueError, TypeError) as error:
            # Validator messages can contain customer details.
            checks["stored_record_validation"] = check_result(False, reason=type(error).__name__)
        else:
            checks["stored_record_validation"] = check_result(True)
    return finalize_result(config, checks)


EVALUATORS = {
    "payments": reconcile_payments,
    "order_items": reconcile_order_items,
}


def run_reconciliation(engine, config) -> dict:
    """Load the configured sources and execute reconciliation."""

    validate_config(config)

    if config["dataset"] in seed_sources.BASELINES:
        if engine is not None:
            raise ValueError("Seed datasets use managed source sessions.")
        snapshot = seed_sources.extract_seed_snapshot(config["dataset"])
        return reconcile_seed(snapshot, config)

    sources = (
        config["expected_source"],
        config["actual_source"],
    )

    extractor = EXTRACTORS[sources]
    evaluator = EVALUATORS[config["dataset"]]

    snapshot = extractor(engine)

    return evaluator(snapshot, config)
