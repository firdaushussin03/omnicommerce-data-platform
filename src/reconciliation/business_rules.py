from decimal import Decimal, Inexact, localcontext

import pandas as pd

from reconciliation.comparisons import group_totals

from validate_order_items import validate_order_items

INITIAL_ORDER_ITEM_CONTROLS = {
    "parent_orders": 100_000,
    "parent_products": 1_000,
    "item_rows": 245_070,
    "total_orders": 100_000,
    "total_items": 245_070,
    "total_units": 347_701,
    "total_value": Decimal("43510455.90"),
}


def order_item_totals(
    items: pd.DataFrame,
) -> pd.DataFrame:
    """Calculate financial totals for each order."""

    required = ["order_id", "quantity", "unit_price"]

    if items[required].isna().any().any():
        raise ValueError("Null order item aggregate input.")

    with localcontext() as context:
        context.prec = 40
        context.traps[Inexact] = True

        data = items.assign(
            line_value=items["quantity"] * items["unit_price"]
        )

        return group_totals(
            data,
            key_columns=["order_id"],
            sum_columns=["quantity", "line_value"],
        ).rename(columns={
            "row_count": "item_count",
            "quantity": "total_units",
            "line_value": "total_value",
        })


def order_item_dataset_totals(
    order_totals: pd.DataFrame,
) -> dict:
    """Calculate dataset-level controls from order-level totals."""

    with localcontext() as context:
        context.prec = 40
        context.traps[Inexact] = True

        return {
            "total_orders": len(order_totals),
            "total_items": sum(order_totals["item_count"]),
            "total_units": sum(order_totals["total_units"]),
            "total_value": sum(
                order_totals["total_value"],
                Decimal("0.00"),
            ),
        }

def initial_snapshot_controls(
    snapshot,
    expected_totals: dict,
    actual_totals: dict,
) -> dict:
    """Compare both datasets against the initial seed baseline."""

    parent_counts = {
        "parent_orders": len(snapshot.orders),
        "parent_products": len(snapshot.products),
    }

    generated = {
        **parent_counts,
        "item_rows": len(snapshot.expected_items),
        **expected_totals,
    }

    stored = {
        **parent_counts,
        "item_rows": len(snapshot.actual_items),
        **actual_totals,
    }

    return {
        "baseline": INITIAL_ORDER_ITEM_CONTROLS.copy(),
        "generated": generated,
        "stored": stored,
        "matches": (
            generated == INITIAL_ORDER_ITEM_CONTROLS
            and stored == INITIAL_ORDER_ITEM_CONTROLS
        ),
    }


def stored_order_item_validation(snapshot) -> None:
    """Reuse the existing order item business validator."""

    validate_order_items(
        order_items=snapshot.actual_items,
        orders=snapshot.orders,
        products=snapshot.products,
        expected_count=len(snapshot.expected_items),
    )