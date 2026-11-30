from timeit import timeit

# Generate 100,000 customer IDs.
customer_ids_list = [
    f"CUST{number:05d}"
    for number in range(1, 100001)
]

# Convert the list into a set.
customer_ids_set = set(customer_ids_list)

# Search for a customer ID that does not exist.
target = "CUST999999"

# Measure list membership performance.
list_time = timeit(
    lambda: target in customer_ids_list,
    number=1000
)

# Measure set membership performance.
set_time = timeit(
    lambda: target in customer_ids_set,
    number=1000
)

print(f"Total customer IDs: {len(customer_ids_list):,}")
print(f"List lookup time: {list_time:.8f} seconds")
print(f"Set lookup time: {set_time:.8f} seconds")
print(f"Speed ratio: {list_time / set_time:,.2f}x")