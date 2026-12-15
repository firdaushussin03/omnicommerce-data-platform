import great_expectations as gx


ORDER_ITEM_COLUMNS = [
    "order_item_id",
    "order_id",
    "product_id",
    "quantity",
    "unit_price",
]


def order_item_expectations() -> list:
    """Define the order item data quality requirements."""

    return [
        gx.expectations.ExpectTableRowCountToBeBetween(
            min_value=1,
        ),
        gx.expectations.ExpectTableColumnsToMatchSet(
            column_set=ORDER_ITEM_COLUMNS,
            exact_match=True,
        ),
        *[
            gx.expectations.ExpectColumnValuesToNotBeNull(
                column=column,
            )
            for column in ORDER_ITEM_COLUMNS
        ],
        gx.expectations.ExpectColumnValuesToBeUnique(
            column="order_item_id",
        ),
        gx.expectations.ExpectColumnValuesToBeBetween(
            column="quantity",
            min_value=1,
            max_value=4,
        ),
        gx.expectations.ExpectColumnValuesToBeBetween(
            column="unit_price",
            min_value=0,
        ),
    ]