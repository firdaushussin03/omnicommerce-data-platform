"""Adapted from the full customer-extraction heredoc in Step 3.7.3."""
from collections import Counter
from _common import development_engine
from extract_customers import extract_customers


def main():
    with development_engine('crm') as engine:
        customers = extract_customers(engine)
    customer_ids = [customer['customer_id'] for customer in customers]
    timestamps = [customer['created_at'] for customer in customers]
    yearly_distribution = Counter(timestamp.year for timestamp in timestamps)
    print('MySQL customer extraction')
    print('Database: omnicommerce_crm')
    print(f'Extracted customers: {len(customers):,}')
    print(f'Unique customer IDs: {len(set(customer_ids)):,}')
    print(f'Earliest registration: {min(timestamps)}')
    print(f'Latest registration: {max(timestamps)}')
    print('\nRegistration distribution')
    for year, count in sorted(yearly_distribution.items()):
        print(f'{year}: {count:,}')
    print('\nFirst five customer references')
    for customer in customers[:5]:
        print(customer['customer_id'], customer['created_at'])
    assert len(customers) == 10000
    assert len(set(customer_ids)) == 10000
    assert all(t.tzinfo is not None and t.utcoffset().total_seconds() == 0 for t in timestamps)
    print('\nPASS: Full-scale customer extraction successful.')


if __name__ == '__main__':
    main()
