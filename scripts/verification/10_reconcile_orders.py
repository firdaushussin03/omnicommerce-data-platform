"""Adapted from the complete Step 3.7.10A full-scale reconciliation heredoc."""
from time import perf_counter
from _common import development_engine, read_rows
from extract_customers import extract_customers
from generate_orders import generate_orders, build_customer_index
from validate_orders import validate_orders


def main():
    start = perf_counter()
    with development_engine('crm') as crm_engine, development_engine('ecommerce') as ecommerce_engine:
        customers = extract_customers(crm_engine)
        if len(customers) != 10000:
            raise RuntimeError('Unexpected customer population.')
        customer_index = build_customer_index(customers)
        expected_orders = generate_orders(customers=customers, order_count=100000, seed=42)
        expected_index = {order['order_id']: order for order in expected_orders}
        stored_orders = read_rows(ecommerce_engine, '''
            SELECT order_id, customer_id, order_date, order_status, updated_at
            FROM public.orders ORDER BY order_id
        ''')
        stored_index = {order['order_id']: order for order in stored_orders}
        expected_ids = set(expected_index)
        stored_ids = set(stored_index)
        missing_ids = expected_ids - stored_ids
        unexpected_ids = stored_ids - expected_ids
        common_ids = expected_ids & stored_ids
        mismatched_ids = {order_id for order_id in common_ids
                          if expected_index[order_id] != stored_index[order_id]}
        orphan_orders = [order['order_id'] for order in stored_orders
                         if order['customer_id'] not in customer_index]
        invalid_chronology = [order['order_id'] for order in stored_orders
                              if order['customer_id'] in customer_index
                              and order['order_date'] < customer_index[order['customer_id']]]
        print('\nFull order reconciliation')
        print(f'CRM customers: {len(customers):,}')
        print(f'Expected orders: {len(expected_orders):,}')
        print(f'Stored orders: {len(stored_orders):,}')
        print(f'Unique stored IDs: {len(stored_ids):,}')
        print(f'Missing order IDs: {len(missing_ids):,}')
        print(f'Unexpected order IDs: {len(unexpected_ids):,}')
        print(f'Mismatched orders: {len(mismatched_ids):,}')
        print(f'Orphan orders: {len(orphan_orders):,}')
        print(f'Orders before customer registration: {len(invalid_chronology):,}')
        if missing_ids:
            print('Missing ID sample:', sorted(missing_ids)[:5])
        if unexpected_ids:
            print('Unexpected ID sample:', sorted(unexpected_ids)[:5])
        for order_id in sorted(mismatched_ids)[:5]:
            print(f'\nMismatch: {order_id}')
            print('Expected:', expected_index[order_id])
            print('Stored:  ', stored_index[order_id])
        if (len(expected_orders) != 100000 or len(expected_ids) != 100000
                or len(stored_orders) != 100000 or len(stored_ids) != 100000
                or missing_ids or unexpected_ids or mismatched_ids or orphan_orders or invalid_chronology):
            raise RuntimeError('Full order reconciliation failed.')
        validate_orders(orders=stored_orders, customers=customers, expected_count=100000)
        print(f'\nVerification duration: {perf_counter()-start:.4f} seconds')
        print('PASS: All stored orders match the generated dataset.')
        print('PASS: Cross-database referential integrity verified.')
        print('PASS: Stored order business rules verified.')
        print('No database records were modified.')


if __name__ == '__main__':
    main()
