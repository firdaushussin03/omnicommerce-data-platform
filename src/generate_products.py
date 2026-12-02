import csv
import random

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path


PRODUCT_CATALOG_FILE = (
    Path(__file__).resolve().parent
    / "reference_data"
    / "product_catalog.csv"
)

BRANDS = (
    "OC Aster",
    "OC Nova",
    "OC Zenith",
    "OC Vertex",
    "OC Terra",
    "OC Aurora",
    "OC Horizon",
    "OC Atlas",
    "OC Prime",
    "OC Origin",
)

CATALOG_AS_OF = datetime(
    2026, 1, 1,
    tzinfo=timezone.utc,
)


@dataclass(frozen=True)
class ProductCandidate:

    sku_prefix: str
    product_name: str
    min_price_cents: int
    max_price_cents: int


def load_product_candidates() -> list[ProductCandidate]:
    """Load and expand product reference templates."""

    candidates = []
    seen_names = set()

    required_fields = {
        "category",
        "sku_prefix",
        "base_name",
        "variants",
        "min_price_cents",
        "max_price_cents",
    }

    with PRODUCT_CATALOG_FILE.open(
        encoding="utf-8",
        newline="",
    ) as file:

        reader = csv.DictReader(file)

        if set(reader.fieldnames or []) != required_fields:
            raise ValueError(
                "Invalid product catalog columns."
            )

        for row in reader:

            if set(row) != required_fields:
                raise ValueError(
                    "Invalid product catalog record."
                )

            if any(
                not isinstance(value, str)
                or not value.strip()
                for value in row.values()
            ):
                raise ValueError(
                    "Product catalog contains blank values."
                )

            sku_prefix = row["sku_prefix"].strip()
            base_name = row["base_name"].strip()

            variants = [
                variant.strip()
                for variant in row["variants"].split("|")
            ]

            if (
                not sku_prefix.isascii()
                or not sku_prefix.isalpha()
                or not sku_prefix.isupper()
                or len(sku_prefix) > 10
            ):
                raise ValueError(
                    f"Invalid SKU prefix: {sku_prefix}"
                )

            if any(not variant for variant in variants):
                raise ValueError(
                    f"Invalid variant for {base_name}."
                )

            min_price = int(row["min_price_cents"])
            max_price = int(row["max_price_cents"])

            if not 0 < min_price <= max_price:
                raise ValueError(
                    f"Invalid price range for {base_name}."
                )

            if max_price > 999_999_999_999:
                raise ValueError(
                    f"Price exceeds NUMERIC(12, 2): {base_name}"
                )

            for brand in BRANDS:

                for variant in variants:

                    product_name = (
                        f"{brand} {base_name} - {variant}"
                    )

                    if len(product_name) > 200:
                        raise ValueError(
                            "Product name exceeds maximum length."
                        )

                    if product_name.casefold() in seen_names:
                        raise ValueError(
                            f"Duplicate product name: {product_name}"
                        )

                    seen_names.add(product_name.casefold())

                    candidates.append(
                        ProductCandidate(
                            sku_prefix=sku_prefix,
                            product_name=product_name,
                            min_price_cents=min_price,
                            max_price_cents=max_price,
                        )
                    )

    if not candidates:
        raise ValueError("Product catalog is empty.")

    return candidates


def generate_products(
    product_count: int,
    seed: int = 42,
) -> list[dict]:
    """Generate repeatable synthetic product records."""

    if type(product_count) is not int:
        raise ValueError(
            "Product count must be an integer."
        )

    if product_count < 0:
        raise ValueError(
            "Product count cannot be negative."
        )

    if type(seed) is not int:
        raise ValueError(
            "Seed must be an integer."
        )

    candidates = load_product_candidates()

    if product_count > len(candidates):
        raise ValueError(
            f"Requested {product_count} products, "
            f"but only {len(candidates)} "
            "unique product combinations are available."
        )

    rng = random.Random(seed)

    rng.shuffle(candidates)

    products = []

    for index, candidate in enumerate(
        candidates[:product_count],
        start=1,
    ):

        price_cents = rng.randint(
            candidate.min_price_cents,
            candidate.max_price_cents,
        )

        unit_price = Decimal(price_cents).scaleb(-2)

        created_at = CATALOG_AS_OF - timedelta(
            seconds=rng.randint(
                1,
                365 * 24 * 60 * 60,
            )
        )

        product = {
            "product_id": f"PROD{index:05d}",
            "sku": f"{candidate.sku_prefix}-{index:05d}",
            "product_name": candidate.product_name,
            "unit_price": unit_price,
            "is_active": index % 20 != 0,
            "created_at": created_at,
            "updated_at": created_at,
        }

        products.append(product)

    return products