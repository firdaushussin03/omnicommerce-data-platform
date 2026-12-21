"""Great Expectations checks for one payment-attempt DataFrame."""

import great_expectations as gx

from validate_payments import (
    METHODS, ORDER_ID_PATTERN, PAYMENT_COLUMNS, PAYMENT_ID_PATTERN, STATES,
)


def payment_expectations() -> list:
    """Create fresh payment expectations for either GX execution mode."""
    return [
        gx.expectations.ExpectTableRowCountToBeBetween(min_value=1),
        gx.expectations.ExpectTableColumnsToMatchSet(
            column_set=list(PAYMENT_COLUMNS), exact_match=True,
        ),
        *[
            gx.expectations.ExpectColumnValuesToNotBeNull(column=column)
            for column in PAYMENT_COLUMNS
        ],
        gx.expectations.ExpectColumnValuesToBeUnique(column="payment_id"),
        gx.expectations.ExpectColumnValuesToMatchRegex(
            column="payment_id", regex=PAYMENT_ID_PATTERN,
        ),
        gx.expectations.ExpectColumnValuesToMatchRegex(
            column="order_id", regex=ORDER_ID_PATTERN,
        ),
        gx.expectations.ExpectColumnValuesToBeInSet(
            column="payment_method", value_set=list(METHODS),
        ),
        gx.expectations.ExpectColumnValuesToBeInSet(
            column="payment_status", value_set=list(STATES),
        ),
        gx.expectations.ExpectColumnValuesToBeBetween(
            column="amount", min_value=0, strict_min=True,
        ),
    ]


def build_payment_suite():
    """Keep the in-memory suite used by the payment tests and script 18."""
    suite = gx.ExpectationSuite(name="payments")
    for check in payment_expectations():
        suite.add_expectation(check)
    return suite


def check_payment_frame(frame):
    """Validate in memory before any payments are loaded into PostgreSQL."""
    context = gx.get_context(mode="ephemeral")
    source = context.data_sources.add_pandas(name="payment_source")
    asset = source.add_dataframe_asset(name="payment_attempts")
    batch = asset.add_batch_definition_whole_dataframe(name="all_attempts")
    suite = context.suites.add(build_payment_suite())
    definition = context.validation_definitions.add(
        gx.ValidationDefinition(name="check_payments", data=batch, suite=suite)
    )
    return definition.run(batch_parameters={"dataframe": frame})
