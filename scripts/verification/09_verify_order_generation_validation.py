"""Adapted from Step 3.7.5 extraction/generation/validation timing heredoc."""
from time import perf_counter
from _common import development_engine
from extract_customers import extract_customers
from generate_orders import generate_orders
from validate_orders import validate_orders


def main():
    with development_engine('crm') as engine:
        start = perf_counter()
        customers = extract_customers(engine)
        extraction_duration = perf_counter() - start
    if len(customers) != 10000:
        raise RuntimeError('Unexpected customer population.')
    start = perf_counter()
    orders = generate_orders(customers=customers, order_count=100000, seed=42)
    generation_duration = perf_counter() - start
    start = perf_counter()
    validate_orders(orders=orders, customers=customers, expected_count=100000)
    validation_duration = perf_counter() - start
    print('\nExecution summary')
    print(f'Extracted customers: {len(customers):,}')
    print(f'Generated orders: {len(orders):,}')
    print(f'Validated orders: {len(orders):,}')
    print('\nPerformance summary')
    print(f'Extraction duration: {extraction_duration:.4f} seconds')
    print(f'Generation duration: {generation_duration:.4f} seconds')
    print(f'Validation duration: {validation_duration:.4f} seconds')
    print(f'Total measured stage duration: {extraction_duration + generation_duration + validation_duration:.4f} seconds')
    print(f'Validation throughput: {len(orders)/validation_duration:,.0f} orders/second')
    print('\nPASS: Customer extraction successful.')
    print('PASS: Order generation successful.')
    print('PASS: Independent order validation successful.')
    print('No orders were written to PostgreSQL.')


if __name__ == '__main__':
    main()
