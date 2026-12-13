"""Reconstructed customer generation and timestamp profile (Step 3.7.2B)."""
from collections import Counter
from _common import PROJECT_ROOT  # Makes project src imports available.
from generate_customers import generate_customers
from validate_customers import validate_customers


def main():
    customers = generate_customers(10000)
    validate_customers(customers, expected_count=10000)
    timestamps = [customer['created_at'] for customer in customers]
    monthly_distribution = Counter(timestamp.strftime('%Y-%m') for timestamp in timestamps)
    print('\nCustomer registration summary')
    print(f'Total customers: {len(customers):,}')
    print(f'Earliest registration: {min(timestamps)}')
    print(f'Latest registration: {max(timestamps)}')
    print(f'Unique timestamps: {len(set(timestamps)):,}')
    print(f'Registration months: {len(monthly_distribution)}')
    print('\nMonthly registration distribution')
    for month, count in sorted(monthly_distribution.items()):
        print(f'{month}: {count:,}')
    print('\nPrefix stability verification')
    assert generate_customers(10) == customers[:10]
    print('PASS: Customer generation is prefix-stable.')


if __name__ == '__main__':
    main()
