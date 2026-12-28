"""Shared GX rules for stored source data and decoded landing batches."""

import great_expectations as gx

from generate_orders import ORDER_STATUSES
from ingestion.records import FIELDS
from validation.expectations.order_items import order_item_expectations
from validation.expectations.payments import payment_expectations


def source_expectations(table):
    """Create fresh GX objects so one checkpoint never owns another's suite."""
    if table == "order_items":
        return order_item_expectations()
    if table == "payments":
        return payment_expectations()

    fields = FIELDS[table]
    gx_rules = gx.expectations
    checks = [
        gx_rules.ExpectTableRowCountToBeBetween(min_value=1),
        gx_rules.ExpectTableColumnsToMatchSet(column_set=list(fields), exact_match=True),
        *[gx_rules.ExpectColumnValuesToNotBeNull(column=field) for field in fields],
        gx_rules.ExpectColumnValuesToBeUnique(column=fields[0]),
    ]
    if table == "customers":
        checks.extend([
            gx_rules.ExpectColumnValuesToBeUnique(column="email"),
            gx_rules.ExpectColumnValuesToMatchRegex(column="email", regex=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
        ])
    elif table == "customer_addresses":
        checks.append(gx_rules.ExpectColumnValuesToMatchRegex(column="postcode", regex=r"^[0-9]{5}$"))
    elif table == "products":
        checks.extend([
            gx_rules.ExpectColumnValuesToBeUnique(column="sku"),
            gx_rules.ExpectColumnValuesToBeBetween(column="unit_price", min_value=0),
        ])
    elif table == "orders":
        checks.append(gx_rules.ExpectColumnValuesToBeInSet(
            column="order_status", value_set=list(ORDER_STATUSES),
        ))
    else:
        raise ValueError("Unsupported table.")
    return checks
