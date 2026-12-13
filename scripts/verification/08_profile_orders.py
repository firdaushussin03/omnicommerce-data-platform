"""Adapted from the Step 3.7.4 full-scale order-generation heredoc."""
from collections import Counter
from time import perf_counter
from _common import development_engine
from extract_customers import extract_customers
from generate_orders import (generate_orders, build_customer_index, build_customer_weights,
                             ORDER_SIMULATION_START, SIMULATION_CUTOFF)


def main():
    with development_engine('crm') as engine:
        customers = extract_customers(engine)
    assert len(customers) == 10000
    print(f'Extracted customers: {len(customers):,}')
    start = perf_counter()
    orders = generate_orders(customers=customers, order_count=100000, seed=42)
    duration = perf_counter() - start
    customer_index = build_customer_index(customers)
    weights = build_customer_weights(list(customer_index), seed=42)
    order_ids = {order['order_id'] for order in orders}
    purchase_counts = Counter(order['customer_id'] for order in orders)
    status_distribution = Counter(order['order_status'] for order in orders)
    monthly_distribution = Counter(order['order_date'].strftime('%Y-%m') for order in orders)
    segment_counts = Counter(weights.values())
    segment_orders = Counter(weights[order['customer_id']] for order in orders)
    invalid_references = sum(order['customer_id'] not in customer_index for order in orders)
    invalid_chronology = sum(not (customer_index[order['customer_id']] <= order['order_date'] <= order['updated_at'] < SIMULATION_CUTOFF) for order in orders if order['customer_id'] in customer_index)
    out_of_period = sum(not (ORDER_SIMULATION_START <= order['order_date'] < SIMULATION_CUTOFF) for order in orders)
    print('\nOrder generation summary')
    print(f'Generated orders: {len(orders):,}')
    print(f'Unique order IDs: {len(order_ids):,}')
    print(f'Generation duration: {duration:.4f} seconds')
    print(f'Earliest order: {min(order["order_date"] for order in orders)}')
    print(f'Latest order: {max(order["order_date"] for order in orders)}')
    print(f'Latest update: {max(order["updated_at"] for order in orders)}')
    print('\nOrder data quality')
    print(f'Invalid customer references: {invalid_references}')
    print(f'Invalid chronology: {invalid_chronology}')
    print(f'Orders outside simulation period: {out_of_period}')
    print('\nCustomer purchasing behaviour')
    print(f'Customers with orders: {len(purchase_counts):,}')
    print(f'Customers without orders: {len(customers)-len(purchase_counts):,}')
    print(f'Maximum orders per customer: {max(purchase_counts.values()):,}')
    print(f'Average orders per purchasing customer: {len(orders)/len(purchase_counts):.2f}')
    print('\nCustomer purchasing segments')
    for weight, name in {0:'Non-buyers', 1:'Regular buyers', 4:'Frequent buyers'}.items():
        count = segment_counts[weight]
        total = segment_orders[weight]
        print(f'{name}: {count:,} customers | {total:,} orders | Average: {total/count if count else 0:.2f}')
    print('\nOrder status distribution')
    for status, count in sorted(status_distribution.items()):
        print(f'{status}: {count:,} ({count/len(orders)*100:.2f}%)')
    print('\nMonthly order distribution')
    for month, count in sorted(monthly_distribution.items()):
        print(f'{month}: {count:,}')
    print('\nTop five purchasing customers')
    for customer_id, count in purchase_counts.most_common(5):
        print(f'{customer_id}: {count:,} orders')
    print('\nFirst five generated orders')
    for order in orders[:5]:
        print(order)
    assert len(orders) == len(order_ids) == 100000
    assert invalid_references == invalid_chronology == out_of_period == segment_orders[0] == 0
    assert generate_orders(customers, order_count=10, seed=42) == orders[:10]
    print('\nPASS: Order generation is prefix-stable.')
    print('PASS: Full-scale order generation successful.')
    print('No orders were written to PostgreSQL.')


if __name__ == '__main__':
    main()
