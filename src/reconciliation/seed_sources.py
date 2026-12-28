"""Read the four original seed datasets using the dedicated ingestion logins."""

from dataclasses import dataclass

from extract_customers import normalize_customer_references
from generate_customer_addresses import (
    generate_customer_addresses, load_locations, validate_customer_addresses,
)
from generate_customers import generate_customers
from generate_orders import generate_orders
from generate_products import generate_products
from ingestion.extract import pages
from source_accounts import TABLES, source_session
from validate_customers import validate_customers
from validate_orders import validate_orders
from validate_products import validate_products


BASELINES = {
    "customers": 10_000, "customer_addresses": 12_000,
    "products": 1_000, "orders": 100_000,
}
SOURCES = {
    name: source for source, tables in TABLES.items()
    for name in tables if name in BASELINES
}


@dataclass(frozen=True)
class SeedSnapshot:
    dataset: str
    expected: list[dict]
    actual: list[dict]
    customers: list[dict]


def _read(connection, dataset):
    # Use the same allowlisted projection and UTC convention as full ingestion.
    return [row for page in pages(connection, SOURCES[dataset], dataset, 10_000)
            for row in page]


def read_stored(dataset, *, session=source_session):
    """GX needs only the stored records, even when generation would fail."""
    with session(SOURCES[dataset], "ingest") as connection:
        return _read(connection, dataset)


def _references(connection):
    rows = connection.exec_driver_sql(
        "SELECT customer_id, created_at FROM customers ORDER BY customer_id"
    ).mappings()
    customers = normalize_customer_references(rows)
    if len(customers) != BASELINES["customers"]:
        raise ValueError("Unexpected CRM reference population.")
    return customers


def extract_seed_snapshot(dataset, *, session=source_session):
    """Each database gets a read-only snapshot. Generate after releasing it."""
    count = BASELINES[dataset]
    customers = []
    if dataset == "orders":
        with session("crm", "ingest") as connection:
            customers = _references(connection)
    with session(SOURCES[dataset], "ingest") as connection:
        if dataset == "customer_addresses":
            customers = _references(connection)
        actual = _read(connection, dataset)

    if dataset == "customers":
        expected = generate_customers(count)
    elif dataset == "customer_addresses":
        # Derive expected ownership independently of the IDs currently in MySQL.
        ids = [row["customer_id"] for row in generate_customers(BASELINES["customers"])]
        expected = generate_customer_addresses(ids, address_count=count, seed=42)
    elif dataset == "products":
        expected = generate_products(product_count=count, seed=42)
    elif dataset == "orders":
        expected = generate_orders(customers=customers, order_count=count, seed=42)
    else:
        raise ValueError("Unknown seed dataset.")
    return SeedSnapshot(dataset, expected, actual, customers)


def validate_stored(snapshot):
    """Keep the original domain checks independent of row equality."""
    rows = snapshot.actual
    count = BASELINES[snapshot.dataset]
    if snapshot.dataset == "customers":
        validate_customers(rows, expected_count=count)
    elif snapshot.dataset == "customer_addresses":
        ids = [row["customer_id"] for row in snapshot.customers]
        validate_customer_addresses(rows, ids, count, load_locations())
    elif snapshot.dataset == "products":
        validate_products(snapshot.expected, expected_count=count)
        validate_products(rows, expected_count=count)
    elif snapshot.dataset == "orders":
        validate_orders(orders=rows, customers=snapshot.customers, expected_count=count)
    else:
        raise ValueError("Unknown seed dataset.")
