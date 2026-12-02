import argparse

from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

from config import load_ecommerce_config
from database import create_database_engine
from generate_products import generate_products
from validate_products import validate_products
from load_products import load_products


PROJECT_ROOT = Path(__file__).resolve().parents[1]

ALLOWED_TARGETS = {
    "development": (
        "127.0.0.1",
        5439,
        "omnicommerce_ecommerce",
        "ecommerce_user",
    ),
    "test": (
        "127.0.0.1",
        5440,
        "omnicommerce_ecommerce_test",
        "ecommerce_test_user",
    ),
}


def seed_ecommerce(
    product_count: int,
    batch_size: int,
    seed: int = 42,
    target: str = "development",
) -> None:

    if (
        type(product_count) is not int
        or product_count <= 0
    ):
        raise ValueError(
            "Product count must be a positive integer."
        )

    if (
        type(batch_size) is not int
        or batch_size <= 0
    ):
        raise ValueError(
            "Batch size must be a positive integer."
        )

    if target not in ALLOWED_TARGETS:
        raise ValueError(
            f"Unsupported database target: {target}"
        )

    load_dotenv(PROJECT_ROOT / ".env")

    config = load_ecommerce_config()

    actual_target = (
        config.host,
        config.port,
        config.database,
        config.username,
    )

    if actual_target != ALLOWED_TARGETS[target]:
        raise RuntimeError(
            f"Unsafe database configuration for "
            f"target: {target}"
        )

    print(f"Database target: {target}")
    print(f"Database: {config.database}")

    products = generate_products(
        product_count=product_count,
        seed=seed,
    )

    print(
        f"Generated products: {len(products):,}"
    )

    validate_products(
        products=products,
        expected_count=product_count,
    )

    print("PASS: Product validation successful.")

    engine = create_database_engine(
        config=config,
        drivername="postgresql+psycopg",
    )

    try:

        with engine.connect() as connection:

            database = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            username = connection.execute(
                text("SELECT current_user")
            ).scalar_one()

            if (
                database != config.database
                or username != config.username
            ):
                raise RuntimeError(
                    "Unexpected PostgreSQL database identity."
                )

            print(
                "PASS: PostgreSQL connection successful."
            )

            existing_ids = set(
                connection.execute(
                    text("""
                        SELECT product_id
                        FROM public.products
                    """)
                ).scalars()
            )

        expected_ids = {
            product["product_id"]
            for product in products
        }

        unexpected_ids = (
            existing_ids - expected_ids
        )

        if unexpected_ids:
            raise ValueError(
                "Existing products outside the target dataset: "
                f"{sorted(unexpected_ids)[:5]}"
            )

        print(
            f"Existing products: {len(existing_ids):,}"
        )

        print("PASS: Product preflight checks successful.")

        result = load_products(
            engine=engine,
            products=products,
            batch_size=batch_size,
        )

        print("PASS: Product loading successful.")

        with engine.connect() as connection:

            totals = connection.execute(
                text("""
                    SELECT
                        COUNT(*) AS total_products,
                        COUNT(*) FILTER (
                            WHERE is_active = TRUE
                        ) AS active_products,
                        COUNT(*) FILTER (
                            WHERE is_active = FALSE
                        ) AS inactive_products
                    FROM public.products
                """)
            ).mappings().one()

        if totals["total_products"] != product_count:
            raise RuntimeError(
                "Unexpected product count after loading."
            )

        print("\nE-commerce seeding completed successfully.")

        print("\nProducts")

        print(
            f"  Inserted: {result['inserted']:,}"
        )

        print(
            f"  Skipped: {result['skipped']:,}"
        )

        print(
            f"  Database total: "
            f"{totals['total_products']:,}"
        )

        print(
            f"  Active: {totals['active_products']:,}"
        )

        print(
            f"  Inactive: {totals['inactive_products']:,}"
        )

    finally:

        engine.dispose()


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Seed OmniCommerce e-commerce source data."
    )

    parser.add_argument(
        "--product-count",
        type=int,
        default=1000,
        help="Number of products to generate.",
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Number of records per loading batch.",
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducible generation.",
    )

    parser.add_argument(
        "--target",
        choices=["development", "test"],
        default="development",
        help="Intended database environment.",
    )

    args = parser.parse_args()

    seed_ecommerce(
        product_count=args.product_count,
        batch_size=args.batch_size,
        seed=args.seed,
        target=args.target,
    )