from faker import Faker

from malaysian_names import MalaysianNameProvider


def generate_customers(count: int) -> list[dict]:

    if type(count) is not int:
        raise TypeError(
            "Customer count must be an integer."
        )

    if count < 0:
        raise ValueError(
            "Customer count cannot be negative."
        )

    fake = Faker("en_MS")

    fake.add_provider(MalaysianNameProvider)

    fake.seed_instance(42)

    customers = []

    for number in range(1, count + 1):

        customer_id = f"CUST{number:05d}"

        customer = {
            "customer_id": customer_id,
            "full_name": fake.malaysian_name(),
            "email": f"{customer_id.lower()}@example.com",
        }

        customers.append(customer)

    return customers


if __name__ == "__main__":

    customers = generate_customers(5)

    for customer in customers:
        print(customer)