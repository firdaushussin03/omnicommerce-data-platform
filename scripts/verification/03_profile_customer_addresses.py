"""Reconstructed address generator/validation smoke check from CRM milestone."""
from collections import Counter
from _common import PROJECT_ROOT
from generate_customers import generate_customers
from generate_customer_addresses import generate_customer_addresses
from load_customer_addresses import validate_address_batch


def main():
    customers = generate_customers(10000)
    ids = [customer['customer_id'] for customer in customers]
    addresses = generate_customer_addresses(customer_ids=ids, address_count=12000)
    validate_address_batch(addresses)
    counts = Counter(row['customer_id'] for row in addresses)
    print(f'Addresses: {len(addresses):,}')
    print(f'Unique address IDs: {len({row["address_id"] for row in addresses}):,}')
    print('Addresses per customer:', dict(sorted(Counter(counts.values()).items())))
    print('State distribution:', dict(sorted(Counter(row['state'] for row in addresses).items())))
    assert len(addresses) == 12000
    assert len({row['address_id'] for row in addresses}) == 12000
    assert set(counts) == set(ids)
    assert Counter(counts.values()) == {1: 8000, 2: 2000}
    print('PASS: Address generation checks.')


if __name__ == '__main__':
    main()
