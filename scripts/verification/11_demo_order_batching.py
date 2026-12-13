"""Adapted from the batch-processing Q&A terminal example; no database access."""
def main():
    orders = [f'ORD{number:06d}' for number in range(1, 11)]
    batch_size = 3
    for start in range(0, len(orders), batch_size):
        batch = orders[start:start + batch_size]
        print(f'Start index: {start}')
        print(f'End index: {start + batch_size}')
        print(f'Batch: {batch}')
        print(f'Batch size: {len(batch)}\n')


if __name__ == '__main__':
    main()
