import os
import subprocess
import sys

from pathlib import Path

from datetime import timedelta, timezone
from decimal import Decimal

import pytest

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from generate_products import generate_products
from load_products import load_products

PROJECT_ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture
def sample_products():

    return generate_products(4)


def fetch_products(engine) -> list[dict]:

    with engine.connect() as connection:

        result = connection.execute(
            text("""
                SELECT
                    product_id,
                    sku,
                    product_name,
                    unit_price,
                    is_active,
                    created_at,
                    updated_at
                FROM public.products
                ORDER BY product_id
            """)
        )

        return [
            dict(row)
            for row in result.mappings()
        ]


def test_postgres_database_connection(
    postgres_test_engine,
):

    with postgres_test_engine.connect() as connection:

        database = connection.execute(
            text("SELECT current_database()")
        ).scalar_one()

        username = connection.execute(
            text("SELECT current_user")
        ).scalar_one()

    assert database == "omnicommerce_ecommerce_test"
    assert username == "ecommerce_test_user"


def test_insert_new_products(
    clean_postgres_engine,
    sample_products,
):

    result = load_products(
        engine=clean_postgres_engine,
        products=sample_products,
        batch_size=2,
    )

    assert result == {
        "inserted": 4,
        "skipped": 0,
    }

    stored_products = fetch_products(
        clean_postgres_engine
    )

    assert stored_products == sample_products

    for product in stored_products:

        assert isinstance(
            product["unit_price"],
            Decimal,
        )

        assert (
            product["unit_price"]
            .as_tuple().exponent == -2
        )

        assert type(product["is_active"]) is bool

        assert (
            product["created_at"].utcoffset()
            is not None
        )

        assert (
            product["updated_at"].utcoffset()
            is not None
        )


def test_identical_product_load_is_idempotent(
    clean_postgres_engine,
    sample_products,
):

    first_result = load_products(
        clean_postgres_engine,
        sample_products,
    )

    before = fetch_products(
        clean_postgres_engine
    )

    second_result = load_products(
        clean_postgres_engine,
        sample_products,
    )

    after = fetch_products(
        clean_postgres_engine
    )

    assert first_result == {
        "inserted": 4,
        "skipped": 0,
    }

    assert second_result == {
        "inserted": 0,
        "skipped": 4,
    }

    assert before == after


def test_insert_only_missing_products(
    clean_postgres_engine,
    sample_products,
):

    load_products(
        clean_postgres_engine,
        sample_products[:2],
    )

    result = load_products(
        clean_postgres_engine,
        sample_products,
    )

    assert result == {
        "inserted": 2,
        "skipped": 2,
    }

    assert (
        fetch_products(clean_postgres_engine)
        == sample_products
    )


def test_conflicting_product_is_rejected(
    clean_postgres_engine,
    sample_products,
):

    load_products(
        clean_postgres_engine,
        sample_products,
    )

    before = fetch_products(
        clean_postgres_engine
    )

    conflicting_product = {
        **sample_products[0],
        "unit_price": Decimal("199.99"),
    }

    with pytest.raises(
        ValueError,
        match="Conflicting product data",
    ):

        load_products(
            clean_postgres_engine,
            [conflicting_product],
        )

    assert (
        fetch_products(clean_postgres_engine)
        == before
    )


def test_duplicate_sku_is_rejected(
    clean_postgres_engine,
    sample_products,
):

    load_products(
        clean_postgres_engine,
        [sample_products[3]],
    )

    before = fetch_products(
        clean_postgres_engine
    )

    duplicate_sku_product = {
        **sample_products[0],
        "sku": sample_products[3]["sku"],
    }

    with pytest.raises(IntegrityError) as error:

        load_products(
            clean_postgres_engine,
            [duplicate_sku_product],
        )

    assert error.value.orig.sqlstate == "23505"

    assert (
        error.value.orig.diag.constraint_name
        == "products_sku_key"
    )

    assert (
        fetch_products(clean_postgres_engine)
        == before
    )


def test_rollback_when_later_batch_has_duplicate_sku(
    clean_postgres_engine,
    sample_products,
):

    load_products(
        clean_postgres_engine,
        [sample_products[3]],
    )

    before = fetch_products(
        clean_postgres_engine
    )

    products = [
        sample_products[0],
        sample_products[1],
        {
            **sample_products[2],
            "sku": sample_products[3]["sku"],
        },
    ]

    with pytest.raises(IntegrityError) as error:

        load_products(
            clean_postgres_engine,
            products,
            batch_size=2,
        )

    assert error.value.orig.sqlstate == "23505"

    assert (
        error.value.orig.diag.constraint_name
        == "products_sku_key"
    )

    assert (
        fetch_products(clean_postgres_engine)
        == before
    )


def test_rollback_when_later_batch_has_conflict(
    clean_postgres_engine,
    sample_products,
):

    load_products(
        clean_postgres_engine,
        [sample_products[2]],
    )

    before = fetch_products(
        clean_postgres_engine
    )

    products = [
        sample_products[0],
        sample_products[1],
        {
            **sample_products[2],
            "unit_price": Decimal("299.99"),
        },
    ]

    with pytest.raises(
        ValueError,
        match="Conflicting product data",
    ):

        load_products(
            clean_postgres_engine,
            products,
            batch_size=2,
        )

    assert (
        fetch_products(clean_postgres_engine)
        == before
    )


def test_invalid_product_is_rejected(
    clean_postgres_engine,
    sample_products,
):

    sample_products[0]["unit_price"] = (
        Decimal("-10.00")
    )

    with pytest.raises(
        ValueError,
        match="Price outside allowed range",
    ):

        load_products(
            clean_postgres_engine,
            sample_products,
        )

    assert (
        fetch_products(clean_postgres_engine)
        == []
    )


def test_empty_product_load(
    clean_postgres_engine,
):

    result = load_products(
        clean_postgres_engine,
        [],
    )

    assert result == {
        "inserted": 0,
        "skipped": 0,
    }

    assert (
        fetch_products(clean_postgres_engine)
        == []
    )


@pytest.mark.parametrize(
    "batch_size",
    [0, -1, 1.5, "2", True],
)
def test_invalid_batch_size(
    clean_postgres_engine,
    sample_products,
    batch_size,
):

    with pytest.raises(
        ValueError,
        match="Batch size must be a positive integer",
    ):

        load_products(
            clean_postgres_engine,
            sample_products,
            batch_size=batch_size,
        )

    assert (
        fetch_products(clean_postgres_engine)
        == []
    )


def test_equivalent_timezone_rerun(
    clean_postgres_engine,
    sample_products,
):

    load_products(
        clean_postgres_engine,
        sample_products,
    )

    before = fetch_products(
        clean_postgres_engine
    )

    malaysia_timezone = timezone(
        timedelta(hours=8)
    )

    converted_products = []

    for product in sample_products:

        converted_product = {
            **product,
            "created_at": (
                product["created_at"]
                .astimezone(malaysia_timezone)
            ),
            "updated_at": (
                product["updated_at"]
                .astimezone(malaysia_timezone)
            ),
        }

        converted_products.append(
            converted_product
        )

    result = load_products(
        clean_postgres_engine,
        converted_products,
    )

    assert result == {
        "inserted": 0,
        "skipped": 4,
    }

    assert (
        fetch_products(clean_postgres_engine)
        == before
    )

def run_seed_ecommerce(
    engine,
    product_count: int,
    target: str = "test",
    check: bool = True,
):

    database_url = engine.url

    assert (
        database_url.database
        == "omnicommerce_ecommerce_test"
    )

    assert database_url.host == "127.0.0.1"
    assert database_url.port == 5440

    assert (
        database_url.username
        == "ecommerce_test_user"
    )

    test_environment = os.environ.copy()

    test_environment.update({
        "ECOMMERCE_DB_HOST": database_url.host,
        "ECOMMERCE_DB_PORT": str(database_url.port),
        "ECOMMERCE_DB_NAME": database_url.database,
        "ECOMMERCE_DB_USER": database_url.username,
        "ECOMMERCE_DB_PASSWORD": database_url.password,
    })

    command = [
        sys.executable,
        str(PROJECT_ROOT / "src" / "seed_ecommerce.py"),
        "--product-count",
        str(product_count),
        "--batch-size",
        "2",
        "--target",
        target,
    ]

    return subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=test_environment,
        capture_output=True,
        text=True,
        check=check,
    )


def test_ecommerce_seed_script_end_to_end(
    clean_postgres_engine,
):

    first_run = run_seed_ecommerce(
        clean_postgres_engine,
        product_count=5,
    )

    assert (
        "E-commerce seeding completed successfully."
        in first_run.stdout
    )

    assert "Inserted: 5" in first_run.stdout
    assert "Skipped: 0" in first_run.stdout

    before = fetch_products(
        clean_postgres_engine
    )

    assert before == generate_products(5)

    second_run = run_seed_ecommerce(
        clean_postgres_engine,
        product_count=5,
    )

    assert (
        "E-commerce seeding completed successfully."
        in second_run.stdout
    )

    assert "Inserted: 0" in second_run.stdout
    assert "Skipped: 5" in second_run.stdout

    after = fetch_products(
        clean_postgres_engine
    )

    assert before == after


def test_ecommerce_seed_growth_and_shrink_protection(
    clean_postgres_engine,
):

    run_seed_ecommerce(
        clean_postgres_engine,
        product_count=3,
    )

    original_products = fetch_products(
        clean_postgres_engine
    )

    growth_result = run_seed_ecommerce(
        clean_postgres_engine,
        product_count=5,
    )

    assert "Inserted: 2" in growth_result.stdout
    assert "Skipped: 3" in growth_result.stdout

    expanded_products = fetch_products(
        clean_postgres_engine
    )

    assert len(expanded_products) == 5

    assert (
        expanded_products[:3]
        == original_products
    )

    assert (
        expanded_products
        == generate_products(5)
    )

    shrink_result = run_seed_ecommerce(
        clean_postgres_engine,
        product_count=3,
        check=False,
    )

    assert shrink_result.returncode != 0

    assert (
        "Existing products outside the target dataset"
        in shrink_result.stderr
    )

    assert (
        fetch_products(clean_postgres_engine)
        == expanded_products
    )


def test_ecommerce_seed_rejects_wrong_target(
    clean_postgres_engine,
):

    result = run_seed_ecommerce(
        clean_postgres_engine,
        product_count=5,
        target="development",
        check=False,
    )

    assert result.returncode != 0

    assert (
        "Unsafe database configuration"
        in result.stderr
    )

    assert (
        fetch_products(clean_postgres_engine)
        == []
    )