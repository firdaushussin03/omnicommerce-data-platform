import argparse

from pathlib import Path
from time import perf_counter

from dotenv import load_dotenv
from sqlalchemy import text

from config import (
    load_crm_config,
    load_ecommerce_config,
)
from database import create_database_engine

from generate_products import generate_products
from validate_products import validate_products
from load_products import load_products

from extract_customers import extract_customers
from generate_orders import (
    MAX_ORDER_COUNT,
    generate_orders,
)
from validate_orders import validate_orders
from load_orders import load_orders
from seed_payments import seed_payments
from seed_order_items import seed_order_items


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


CRM_TARGETS = {
    "development": (
        "127.0.0.1",
        3307,
        "omnicommerce_crm",
        "crm_user",
    ),
    "test": (
        "127.0.0.1",
        3308,
        "omnicommerce_crm_test",
        "crm_test_user",
    ),
}


def _configuration_identity(config) -> tuple:

    return (
        config.host,
        config.port,
        config.database,
        config.username,
    )


def _verify_crm_identity(engine, config) -> None:

    with engine.connect() as connection:

        database, account = connection.execute(
            text("""
                SELECT
                    DATABASE(),
                    CURRENT_USER()
            """)
        ).one()

        if (
            database != config.database
            or account.split("@", 1)[0]
            != config.username
        ):
            raise RuntimeError(
                "Unexpected MySQL database identity."
            )


def _verify_ecommerce_identity(engine, config) -> None:

    with engine.connect() as connection:

        database, username = connection.execute(
            text("""
                SELECT
                    current_database(),
                    current_user
            """)
        ).one()

        if (
            database != config.database
            or username != config.username
        ):
            raise RuntimeError(
                "Unexpected PostgreSQL database identity."
            )


def _verify_existing_population(
    connection,
    statement,
    expected_ids: set[str],
    dataset: str,
) -> int:

    existing_ids = set(
        connection.execute(
            statement
        ).scalars()
    )

    unexpected_ids = (
        existing_ids - expected_ids
    )

    if unexpected_ids:

        raise ValueError(
            f"Existing {dataset} outside the target dataset: "
            f"{sorted(unexpected_ids)[:5]}"
        )

    return len(existing_ids)


def seed_ecommerce(
    product_count: int,
    batch_size: int,
    seed: int = 42,
    target: str = "development",
    order_count: int | None = None,
    include_order_items: bool = False,
    include_payments: bool = False,
) -> None:

    workflow_start = perf_counter()

    # 01. Validate orchestration arguments.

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

    if type(seed) is not int:
        raise TypeError(
            "Seed must be an integer."
        )

    if target not in ALLOWED_TARGETS:
        raise ValueError(
            f"Unsupported database target: {target}"
        )

    if order_count is not None:

        if type(order_count) is not int:
            raise TypeError(
                "Order count must be an integer."
            )

        if not 1 <= order_count <= MAX_ORDER_COUNT:
            raise ValueError(
                "Order count must be between "
                f"1 and {MAX_ORDER_COUNT}."
            )

    if type(include_order_items) is not bool:
        raise TypeError("include_order_items must be a boolean.")

    if include_order_items and order_count is None:
        raise ValueError("Order item seeding requires an order count.")

    if type(include_payments) is not bool:
        raise TypeError("include_payments must be a boolean.")

    if include_payments and not include_order_items:
        raise ValueError("Payment seeding requires order item seeding.")

    # 02. Load and verify database configurations.

    load_dotenv(PROJECT_ROOT / ".env")

    ecommerce_config = load_ecommerce_config()

    if (
        _configuration_identity(ecommerce_config)
        != ALLOWED_TARGETS[target]
    ):
        raise RuntimeError(
            "Unsafe database configuration for "
            f"target: {target}"
        )

    crm_config = None

    if order_count is not None:

        crm_config = load_crm_config()

        if (
            _configuration_identity(crm_config)
            != CRM_TARGETS[target]
        ):
            raise RuntimeError(
                "Unsafe CRM database configuration for "
                f"target: {target}"
            )

    print(f"Database target: {target}")
    print(f"Database: {ecommerce_config.database}")

    if crm_config is not None:
        print(f"CRM database: {crm_config.database}")

    if include_payments:
        mode = "PRODUCTS, ORDERS, ORDER ITEMS AND PAYMENTS"
    elif include_order_items:
        mode = "PRODUCTS, ORDERS AND ORDER ITEMS"
    elif order_count is not None:
        mode = "PRODUCTS AND ORDERS"
    else:
        mode = "PRODUCTS ONLY"

    print(f"Mode: {mode}")

    ecommerce_engine = None
    crm_engine = None

    customers = []
    orders = []

    timings = {}

    try:

        # 03. Establish and verify connections.

        ecommerce_engine = create_database_engine(
            config=ecommerce_config,
            drivername="postgresql+psycopg",
        )

        _verify_ecommerce_identity(
            ecommerce_engine,
            ecommerce_config,
        )

        print(
            "PASS: PostgreSQL connection successful."
        )

        if crm_config is not None:

            crm_engine = create_database_engine(
                config=crm_config,
                drivername="mysql+mysqlconnector",
            )

            _verify_crm_identity(
                crm_engine,
                crm_config,
            )

            print(
                "PASS: MySQL connection successful."
            )

        # 04. Generate and validate products.

        start = perf_counter()

        products = generate_products(
            product_count=product_count,
            seed=seed,
        )

        timings["Product generation"] = (
            perf_counter() - start
        )

        print(
            f"Generated products: {len(products):,}"
        )

        start = perf_counter()

        validate_products(
            products=products,
            expected_count=product_count,
        )

        timings["Product validation"] = (
            perf_counter() - start
        )

        print(
            "PASS: Product validation successful."
        )

        # 05. Extract customers and prepare orders,
        # if order seeding was requested.

        if order_count is not None:

            start = perf_counter()

            customers = extract_customers(
                crm_engine
            )

            timings["Customer extraction"] = (
                perf_counter() - start
            )

            print(
                f"Extracted customers: {len(customers):,}"
            )

            start = perf_counter()

            orders = generate_orders(
                customers=customers,
                order_count=order_count,
                seed=seed,
            )

            timings["Order generation"] = (
                perf_counter() - start
            )

            print(
                f"Generated orders: {len(orders):,}"
            )

            start = perf_counter()

            validate_orders(
                orders=orders,
                customers=customers,
                expected_count=order_count,
            )

            timings["Order validation"] = (
                perf_counter() - start
            )

            print(
                "PASS: Order validation successful."
            )

        # 06. Verify existing database populations.
        # Both requested datasets are checked before
        # either loader begins writing records.

        expected_product_ids = {
            product["product_id"]
            for product in products
        }

        with ecommerce_engine.connect() as connection:

            existing_products = (
                _verify_existing_population(
                    connection=connection,
                    statement=text("""
                        SELECT product_id
                        FROM public.products
                    """),
                    expected_ids=expected_product_ids,
                    dataset="products",
                )
            )

            print(
                f"Existing products: {existing_products:,}"
            )

            print(
                "PASS: Product preflight checks successful."
            )

            # Catalog expansion can change deterministic product weights
            # and invalidate previously seeded item records.
            if existing_products != product_count:
                has_items = connection.execute(text("""
                    SELECT EXISTS (
                        SELECT 1 FROM public.order_items
                    )
                """)).scalar_one()

                if has_items:
                    raise ValueError(
                        "Cannot expand the product catalog after order items "
                        "have been seeded. Preserve the initial catalog."
                    )

            if order_count is not None:

                expected_order_ids = {
                    order["order_id"]
                    for order in orders
                }

                existing_orders = (
                    _verify_existing_population(
                        connection=connection,
                        statement=text("""
                            SELECT order_id
                            FROM public.orders
                        """),
                        expected_ids=expected_order_ids,
                        dataset="orders",
                    )
                )

                print(
                    f"Existing orders: {existing_orders:,}"
                )

                print(
                    "PASS: Order preflight checks successful."
                )

        # 07. Load products transactionally.

        start = perf_counter()

        product_result = load_products(
            engine=ecommerce_engine,
            products=products,
            batch_size=batch_size,
        )

        timings["Product loading"] = (
            perf_counter() - start
        )

        print(
            "PASS: Product loading successful."
        )

        # Verify the committed product population.

        with ecommerce_engine.connect() as connection:

            product_totals = connection.execute(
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

        if (
            product_totals["total_products"]
            != product_count
        ):
            raise RuntimeError(
                "Unexpected product count after loading."
            )

        # 08. Load orders transactionally.

        order_result = None
        order_totals = None

        if order_count is not None:

            start = perf_counter()

            order_result = load_orders(
                engine=ecommerce_engine,
                orders=orders,
                customers=customers,
                batch_size=batch_size,
            )

            timings["Order loading"] = (
                perf_counter() - start
            )

            print(
                "PASS: Order loading successful."
            )

            # Verify the committed order population.

            with ecommerce_engine.connect() as connection:

                order_totals = connection.execute(
                    text("""
                        SELECT
                            COUNT(*) AS total_orders,
                            COUNT(DISTINCT customer_id)
                                AS purchasing_customers,
                            MIN(order_date)
                                AS earliest_order,
                            MAX(order_date)
                                AS latest_order,
                            MAX(updated_at)
                                AS latest_update
                        FROM public.orders
                    """)
                ).mappings().one()

            if order_totals["total_orders"] != order_count:

                raise RuntimeError(
                    "Unexpected order count after loading."
                )

        # 09. Optionally seed items from the committed parent records.

        item_result = None

        if include_order_items:
            item_result = seed_order_items(
                engine=ecommerce_engine,
                batch_size=batch_size,
                seed=seed,
            )

            timings.update({
                "Order item reference extraction": item_result["extraction_seconds"],
                "Order item generation": item_result["generation_seconds"],
                "Order item loading": item_result["loading_seconds"],
            })

            print("PASS: Order item loading and reconciliation successful.")

        # 10. Generate attempts from the committed baskets only when requested.
        payment_result = None
        if include_payments:
            payment_result = seed_payments(
                engine=ecommerce_engine,
                expected_order_ids=expected_order_ids,
                batch_size=batch_size,
                seed=seed,
                target=target,
            )
            timings.update({
                "Payment reference extraction": payment_result["extraction_seconds"],
                "Payment generation": payment_result["generation_seconds"],
                "Payment loading": payment_result["loading_seconds"],
            })
            print("PASS: Payment loading and readback successful.")

        # 11. Display the final execution summary.

        print(
            "\nE-commerce seeding completed successfully."
        )

        print("\nProducts")

        print(
            f"  Inserted: {product_result['inserted']:,}"
        )

        print(
            f"  Skipped: {product_result['skipped']:,}"
        )

        print(
            f"  Database total: "
            f"{product_totals['total_products']:,}"
        )

        print(
            f"  Active: "
            f"{product_totals['active_products']:,}"
        )

        print(
            f"  Inactive: "
            f"{product_totals['inactive_products']:,}"
        )

        if order_result is not None:

            print("\nOrders")

            print(
                f"  Inserted: {order_result['inserted']:,}"
            )

            print(
                f"  Skipped: {order_result['skipped']:,}"
            )

            print(
                f"  Database total: "
                f"{order_totals['total_orders']:,}"
            )

            print(
                f"  Purchasing customers: "
                f"{order_totals['purchasing_customers']:,}"
            )

            print(
                f"  Customers without orders: "
                f"{len(customers) - order_totals['purchasing_customers']:,}"
            )

            print(
                f"  Earliest order: "
                f"{order_totals['earliest_order']}"
            )

            print(
                f"  Latest order: "
                f"{order_totals['latest_order']}"
            )

            print(
                f"  Latest update: "
                f"{order_totals['latest_update']}"
            )

        if item_result is not None:
            print("\nOrder items")
            print(f"  Generated: {item_result['generated']:,}")
            print(f"  Inserted: {item_result['inserted']:,}")
            print(f"  Skipped: {item_result['skipped']:,}")
            print(f"  Reconciled item total: {item_result['generated']:,}")
            print(f"  Total units: {item_result['total_units']:,}")
            print(f"  Total order value (all statuses): RM {item_result['total_order_value']:,.2f}")

        if payment_result is not None:
            print("\nPayments")
            print(f"  Orders covered: {payment_result['orders']:,}")
            print(f"  Generated attempts: {payment_result['generated']:,}")
            print(f"  Inserted: {payment_result['inserted']:,}")
            print(f"  Skipped: {payment_result['skipped']:,}")
            print(f"  Database total: {payment_result['total']:,}")
            print(f"  Net paid: RM {payment_result['net_paid']:,.2f}")

        # 12. Display performance measurements.

        print("\nPerformance summary")

        for stage, duration in timings.items():

            print(
                f"  {stage}: {duration:.4f} seconds"
            )

        print(
            f"  Total measured stage duration: "
            f"{sum(timings.values()):.4f} seconds"
        )

        print(
            f"  Workflow duration before cleanup: "
            f"{perf_counter() - workflow_start:.4f} seconds"
        )

    finally:

        if crm_engine is not None:
            crm_engine.dispose()

        if ecommerce_engine is not None:
            ecommerce_engine.dispose()


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description=(
            "Seed OmniCommerce e-commerce source data."
        )
    )

    parser.add_argument(
        "--product-count",
        type=int,
        default=1000,
        help="Number of products to generate.",
    )

    parser.add_argument(
        "--order-count",
        type=int,
        default=None,
        help=(
            "Number of orders to generate. "
            "Omit for product-only seeding."
        ),
    )

    parser.add_argument(
        "--include-order-items",
        action="store_true",
        help="Seed order items as well. Requires --order-count.",
    )

    parser.add_argument(
        "--include-payments",
        action="store_true",
        help="Seed payment attempts. Requires --include-order-items and --order-count.",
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

    if args.include_order_items and args.order_count is None:
        parser.error("--include-order-items requires --order-count")

    if args.include_payments and not args.include_order_items:
        parser.error("--include-payments requires --include-order-items")

    seed_ecommerce(
        product_count=args.product_count,
        batch_size=args.batch_size,
        seed=args.seed,
        target=args.target,
        order_count=args.order_count,
        include_order_items=args.include_order_items,
        include_payments=args.include_payments,
    )
