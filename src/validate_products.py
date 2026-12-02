import re

from datetime import datetime, timezone
from decimal import Decimal


REQUIRED_FIELDS = {
    "product_id",
    "sku",
    "product_name",
    "unit_price",
    "is_active",
    "created_at",
    "updated_at",
}

MAX_UNIT_PRICE = Decimal("9999999999.99")

PRODUCT_ID_PATTERN = re.compile(
    r"PROD[0-9]{5}"
)

SKU_PATTERN = re.compile(
    r"[A-Z]{1,10}-[0-9]{5}"
)


def validate_products(
    products: list[dict],
    expected_count: int | None = None,
) -> None:

    if not isinstance(products, list):
        raise ValueError("Products must be a list.")

    if expected_count is not None:

        if (
            type(expected_count) is not int
            or expected_count < 0
        ):
            raise ValueError(
                "Expected count must be a non-negative integer."
            )

        if len(products) != expected_count:
            raise ValueError(
                f"Expected {expected_count} products, "
                f"received {len(products)}."
            )

    seen_product_ids = set()
    seen_skus = set()
    seen_names = set()

    for product in products:

        if not isinstance(product, dict):
            raise ValueError(
                "Product must be a dictionary."
            )

        if set(product) != REQUIRED_FIELDS:
            raise ValueError(
                "Invalid product fields."
            )

        product_id = product["product_id"]
        sku = product["sku"]
        product_name = product["product_name"]
        unit_price = product["unit_price"]
        is_active = product["is_active"]
        created_at = product["created_at"]
        updated_at = product["updated_at"]

        # Validate product ID.
        if (
            not isinstance(product_id, str)
            or not PRODUCT_ID_PATTERN.fullmatch(product_id)
        ):
            raise ValueError(
                f"Invalid product ID: {product_id}"
            )

        # Validate SKU.
        if (
            not isinstance(sku, str)
            or not SKU_PATTERN.fullmatch(sku)
        ):
            raise ValueError(
                f"Invalid SKU: {sku}"
            )

        # Validate product name.
        if (
            not isinstance(product_name, str)
            or not product_name.strip()
            or len(product_name) > 200
        ):
            raise ValueError(
                f"Invalid product name: {product_id}"
            )

        # Validate monetary data type.
        if not isinstance(unit_price, Decimal):
            raise ValueError(
                f"Price must be Decimal: {product_id}"
            )

        # Reject special Decimal values.
        if not unit_price.is_finite():
            raise ValueError(
                f"Price must be finite: {product_id}"
            )

        # Validate monetary range.
        if not Decimal("0.00") < unit_price <= MAX_UNIT_PRICE:
            raise ValueError(
                f"Price outside allowed range: {product_id}"
            )

        # Enforce exactly two decimal places.
        if unit_price.as_tuple().exponent != -2:
            raise ValueError(
                f"Price must have two decimal places: {product_id}"
            )

        # Validate activation status.
        if type(is_active) is not bool:
            raise ValueError(
                f"Invalid activation status: {product_id}"
            )

        # Validate timestamps.
        for field, timestamp in [
            ("created_at", created_at),
            ("updated_at", updated_at),
        ]:

            if (
                not isinstance(timestamp, datetime)
                or timestamp.utcoffset() is None
            ):
                raise ValueError(
                    f"{field} must be a timezone-aware "
                    f"datetime: {product_id}"
                )

        if (
            updated_at.astimezone(timezone.utc)
            < created_at.astimezone(timezone.utc)
        ):
            raise ValueError(
                f"Updated timestamp precedes creation: "
                f"{product_id}"
            )

        # Validate uniqueness.
        normalized_name = (
            product_name.strip().casefold()
        )

        if product_id in seen_product_ids:
            raise ValueError(
                f"Duplicate product ID: {product_id}"
            )

        if sku in seen_skus:
            raise ValueError(
                f"Duplicate SKU: {sku}"
            )

        if normalized_name in seen_names:
            raise ValueError(
                f"Duplicate product name: {product_name}"
            )

        seen_product_ids.add(product_id)
        seen_skus.add(sku)
        seen_names.add(normalized_name)