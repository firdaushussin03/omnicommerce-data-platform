import argparse
import json
import os

from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import Engine

from config import (
    load_crm_config,
    load_ecommerce_config,
)
from database import create_database_engine
from generate_customers import generate_customers
from validate_customers import validate_customers


PROJECT_ROOT = Path(__file__).resolve().parents[1]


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


ECOMMERCE_TARGETS = {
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


LEGACY_TIMESTAMPS = frozenset({
    datetime(2026, 11, 30, 5, 34, 47),
    datetime(2026, 11, 30, 5, 34, 48),
})


def _verify_engine_target(
    engine: Engine,
    targets: dict,
    target: str,
    dialect: str,
) -> None:

    if target not in targets:
        raise ValueError(
            f"Unsupported database target: {target}"
        )

    url = engine.url

    actual_target = (
        url.host,
        url.port,
        url.database,
        url.username,
    )

    if (
        engine.dialect.name != dialect
        or actual_target != targets[target]
    ):
        raise RuntimeError(
            f"Unsafe {dialect} database target."
        )


def _read_customers(
    connection,
    lock: bool = False,
) -> dict:

    query = """
        SELECT
            customer_id,
            full_name,
            email,
            created_at
        FROM customers
        ORDER BY customer_id
    """

    if lock:
        query += " FOR UPDATE"

    return {
        row["customer_id"]: dict(row)
        for row in connection.execute(
            text(query)
        ).mappings()
    }


def _read_addresses(connection) -> list[tuple]:

    result = connection.execute(
        text("""
            SELECT
                address_id,
                customer_id,
                city,
                state,
                postcode
            FROM customer_addresses
            ORDER BY address_id
        """)
    )

    return [tuple(row) for row in result]


def _write_backup(
    backup_path: Path,
    changes: list[dict],
    database: str,
) -> None:

    payload = {
        "database": database,
        "timestamp_convention": "UTC",
        "record_count": len(changes),
        "records": [
            {
                "customer_id": change["customer_id"],
                "old_created_at": (
                    change["old_created_at"].isoformat()
                ),
                "new_created_at": (
                    change["created_at"].isoformat()
                ),
            }
            for change in changes
        ],
    }

    # Exclusive creation prevents overwriting an
    # existing recovery backup.
    descriptor = os.open(
        backup_path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )

    with os.fdopen(
        descriptor,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(payload, file, indent=2)

        file.write("\n")

        file.flush()

        os.fsync(file.fileno())


def verify_no_ecommerce_transactions(
    engine: Engine,
    target: str,
) -> None:

    _verify_engine_target(
        engine,
        ECOMMERCE_TARGETS,
        target,
        "postgresql",
    )

    with engine.connect() as connection:

        database, username = connection.execute(
            text("""
                SELECT
                    current_database(),
                    current_user
            """)
        ).one()

        if (
            database != ECOMMERCE_TARGETS[target][2]
            or username != ECOMMERCE_TARGETS[target][3]
        ):
            raise RuntimeError(
                "Unexpected PostgreSQL database identity."
            )

        transactions_exist = connection.execute(
            text("""
                SELECT
                    EXISTS (
                        SELECT 1 FROM public.orders
                    )
                    OR EXISTS (
                        SELECT 1 FROM public.order_items
                    )
                    OR EXISTS (
                        SELECT 1 FROM public.payments
                    )
            """)
        ).scalar_one()

        if transactions_exist:
            raise RuntimeError(
                "Existing e-commerce transactions detected. "
                "Customer timestamp backfill cancelled."
            )


def backfill_customer_timestamps(
    engine: Engine,
    customer_count: int,
    target: str,
    batch_size: int = 1000,
    apply: bool = False,
    backup_path: Path | None = None,
) -> dict[str, int]:

    if type(customer_count) is not int or customer_count <= 0:
        raise ValueError(
            "Customer count must be a positive integer."
        )

    if type(batch_size) is not int or batch_size <= 0:
        raise ValueError(
            "Batch size must be a positive integer."
        )

    if type(apply) is not bool:
        raise TypeError(
            "Apply must be a boolean."
        )

    _verify_engine_target(
        engine,
        CRM_TARGETS,
        target,
        "mysql",
    )

    generated_customers = generate_customers(
        customer_count
    )

    validate_customers(
        generated_customers,
        expected_count=customer_count,
    )

    expected = {
        customer["customer_id"]: {
            **customer,
            "created_at": customer[
                "created_at"
            ].replace(tzinfo=None),
        }
        for customer in generated_customers
    }

    changes = []

    with engine.begin() as connection:

        database, account = connection.execute(
            text("""
                SELECT
                    DATABASE(),
                    CURRENT_USER()
            """)
        ).one()

        username = account.split("@", 1)[0]

        if (
            database != CRM_TARGETS[target][2]
            or username != CRM_TARGETS[target][3]
        ):
            raise RuntimeError(
                "Unexpected MySQL database identity."
            )

        existing = _read_customers(
            connection,
            lock=apply,
        )

        missing_ids = expected.keys() - existing.keys()

        unexpected_ids = existing.keys() - expected.keys()

        if missing_ids or unexpected_ids:
            raise ValueError(
                "Customer dataset mismatch. "
                f"Missing: {len(missing_ids)}; "
                f"Unexpected: {len(unexpected_ids)}."
            )

        for customer_id, desired in expected.items():

            current = existing[customer_id]

            if (
                current["full_name"] != desired["full_name"]
                or current["email"] != desired["email"]
            ):
                raise ValueError(
                    f"Customer identity mismatch: {customer_id}"
                )

            old_timestamp = current["created_at"]

            new_timestamp = desired["created_at"]

            if old_timestamp == new_timestamp:
                continue

            if old_timestamp not in LEGACY_TIMESTAMPS:
                raise ValueError(
                    "Unexpected existing timestamp: "
                    f"{customer_id}"
                )

            changes.append({
                "customer_id": customer_id,
                "old_created_at": old_timestamp,
                "created_at": new_timestamp,
            })

        planned = len(changes)

        skipped = customer_count - planned

        if not apply:
            return {
                "planned": planned,
                "updated": 0,
                "skipped": skipped,
            }

        if not changes:
            return {
                "planned": 0,
                "updated": 0,
                "skipped": skipped,
            }

        if backup_path is None:
            raise ValueError(
                "A recovery backup path is required."
            )

        addresses_before = _read_addresses(
            connection
        )

        # Create recovery information before updates.
        _write_backup(
            Path(backup_path),
            changes,
            database,
        )

        update_statement = text("""
            UPDATE customers
            SET created_at = :created_at
            WHERE customer_id = :customer_id
              AND created_at = :old_created_at
        """)

        for start in range(
            0,
            planned,
            batch_size,
        ):

            batch = changes[
                start:start + batch_size
            ]

            connection.execute(
                update_statement,
                batch,
            )

        stored = _read_customers(connection)

        if stored != expected:
            raise RuntimeError(
                "Customer reconciliation failed."
            )

        addresses_after = _read_addresses(
            connection
        )

        if addresses_before != addresses_after:
            raise RuntimeError(
                "Customer address reconciliation failed."
            )

        # The transaction commits only after all
        # reconciliation checks pass.

    return {
        "planned": planned,
        "updated": planned,
        "skipped": skipped,
    }


def main() -> None:

    parser = argparse.ArgumentParser(
        description=(
            "Backfill synthetic customer "
            "registration timestamps."
        )
    )

    parser.add_argument(
        "--count",
        type=int,
        required=True,
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
    )

    parser.add_argument(
        "--target",
        choices=["development", "test"],
        required=True,
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help=(
            "Execute updates. Without this flag, "
            "perform a dry run."
        ),
    )

    parser.add_argument(
        "--backup",
        type=Path,
        help="Path for the recovery backup.",
    )

    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env")

    crm_engine = create_database_engine(
        config=load_crm_config(),
        drivername="mysql+mysqlconnector",
    )

    ecommerce_engine = None

    try:

        ecommerce_engine = create_database_engine(
            config=load_ecommerce_config(),
            drivername="postgresql+psycopg",
        )

        verify_no_ecommerce_transactions(
            ecommerce_engine,
            args.target,
        )

        print(
            "PASS: No existing e-commerce transactions."
        )

        result = backfill_customer_timestamps(
            engine=crm_engine,
            customer_count=args.count,
            target=args.target,
            batch_size=args.batch_size,
            apply=args.apply,
            backup_path=args.backup,
        )

        print(f"\nDatabase target: {args.target}")

        print(
            "Mode: "
            + ("APPLY" if args.apply else "DRY RUN")
        )

        print(f"Planned: {result['planned']:,}")

        print(f"Updated: {result['updated']:,}")

        print(f"Skipped: {result['skipped']:,}")

        if not args.apply:
            print(
                "PASS: Preflight checks successful. "
                "No records modified."
            )

        elif result["updated"]:
            print(
                "PASS: Backfill and reconciliation "
                "completed successfully."
            )

            print(f"Recovery backup: {args.backup}")

        else:
            print(
                "PASS: All customers already have "
                "the expected timestamps."
            )

    finally:

        crm_engine.dispose()

        if ecommerce_engine is not None:
            ecommerce_engine.dispose()


if __name__ == "__main__":
    main()