"""Inventory GX checks on parsed rows. File completeness is checked separately."""

import great_expectations as gx

from ingestion.inventory.files import FIELDS, SUPPLIERS


def inventory_expectations():
    return [
        gx.expectations.ExpectTableRowCountToBeBetween(min_value=1),
        gx.expectations.ExpectTableColumnsToMatchSet(column_set=list(FIELDS), exact_match=True),
        *[gx.expectations.ExpectColumnValuesToNotBeNull(column=name) for name in FIELDS],
        gx.expectations.ExpectColumnValuesToBeBetween(column="stock_quantity", min_value=0),
        gx.expectations.ExpectColumnValuesToBeInSet(column="supplier_id", value_set=list(SUPPLIERS)),
    ]
