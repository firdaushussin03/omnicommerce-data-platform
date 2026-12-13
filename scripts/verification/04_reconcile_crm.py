"""Reconstructed CRM reconciliation; includes the historical address comparison."""
from _common import development_engine, read_rows, reconcile
from generate_customers import generate_customers
from generate_customer_addresses import generate_customer_addresses


def main():
    customers = generate_customers(10000)
    addresses = generate_customer_addresses(
        customer_ids=[row['customer_id'] for row in customers], address_count=12000
    )
    # MySQL DATETIME is stored as naive UTC in this project.
    expected_customers = [dict(row, created_at=row['created_at'].replace(tzinfo=None)) for row in customers]
    with development_engine('crm') as engine:
        stored_customers = read_rows(engine, 'SELECT customer_id, full_name, email, created_at FROM customers ORDER BY customer_id')
        stored_addresses = read_rows(engine, 'SELECT address_id, customer_id, city, state, postcode FROM customer_addresses ORDER BY address_id')
    reconcile(expected_customers, stored_customers, 'customer_id', 'customers')
    reconcile(addresses, stored_addresses, 'address_id', 'addresses')
    stored_customer_ids = {row["customer_id"] for row in stored_customers}
    assert all(row["customer_id"] in stored_customer_ids for row in stored_addresses)


if __name__ == '__main__':
    main()
