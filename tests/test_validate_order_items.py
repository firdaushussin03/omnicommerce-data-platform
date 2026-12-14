from datetime import datetime, timezone
from decimal import Decimal

import pytest

from validate_order_items import validate_order_items


@pytest.fixture
def dataset():
    orders = [
        {
            "order_id": f"ORD{number:06d}",
            "order_date": datetime(
                2026, 6, 1,
                tzinfo=timezone.utc,
            ),
        }
        for number in range(1, 3)
    ]

    products = [
        {
            "product_id": f"PROD{number:05d}",
            "unit_price": Decimal("10.00"),
            "is_active": True,
            "created_at": datetime(
                2025, 1, 1,
                tzinfo=timezone.utc,
            ),
        }
        for number in range(1, 7)
    ]

    items = [
        {
            "order_item_id": "OIT000001",
            "order_id": "ORD000001",
            "product_id": "PROD00001",
            "quantity": 1,
            "unit_price": Decimal("10.00"),
        },
        {
            "order_item_id": "OIT000002",
            "order_id": "ORD000002",
            "product_id": "PROD00001",
            "quantity": 2,
            "unit_price": Decimal("10.00"),
        },
    ]

    return items, orders, products


def validate_dataset(dataset):
    items, orders, products = dataset

    validate_order_items(
        order_items=items,
        orders=orders,
        products=products,
        expected_count=len(items),
    )


def test_accept_valid_items(dataset):
    validate_dataset(dataset)


def test_accept_same_product_in_different_orders(dataset):
    items, _, _ = dataset

    assert items[0]["product_id"] == items[1]["product_id"]
    assert items[0]["order_id"] != items[1]["order_id"]

    validate_dataset(dataset)


def test_accept_zero_price(dataset):
    items, _, products = dataset

    products[0]["unit_price"] = Decimal("0.00")

    for item in items:
        item["unit_price"] = Decimal("0.00")

    validate_dataset(dataset)


def test_accept_maximum_quantity(dataset):
    items, _, _ = dataset
    items[0]["quantity"] = 4

    validate_dataset(dataset)


def test_accept_reordered_items(dataset):
    items, _, _ = dataset
    items.reverse()

    validate_dataset(dataset)


def test_accept_nonsequential_item_ids(dataset):
    items, _, _ = dataset
    items[1]["order_item_id"] = "OIT000100"

    validate_dataset(dataset)


@pytest.mark.parametrize(
    "invalid_count",
    [None, True, 0, -1, 2.0, "2", 1000000],
)
def test_reject_invalid_expected_count(
    dataset,
    invalid_count,
):
    items, orders, products = dataset

    with pytest.raises(
        ValueError,
        match="Invalid expected order item count",
    ):
        validate_order_items(
            items, orders, products, invalid_count,
        )


def test_reject_count_mismatch(dataset):
    items, orders, products = dataset

    with pytest.raises(ValueError, match="Expected 3"):
        validate_order_items(
            items, orders, products, 3,
        )


@pytest.mark.parametrize(
    "position",
    [0, 1, 2],
)
def test_reject_non_list_inputs(dataset, position):
    arguments = list(dataset)
    arguments[position] = tuple(arguments[position])

    with pytest.raises(TypeError, match="must be a list"):
        validate_order_items(*arguments, expected_count=2)


def test_reject_non_dictionary_item(dataset):
    items, _, _ = dataset
    items[0] = "INVALID"

    with pytest.raises(
        TypeError,
        match="must be a dictionary",
    ):
        validate_dataset(dataset)


@pytest.mark.parametrize(
    "field",
    [
        "order_item_id",
        "order_id",
        "product_id",
        "quantity",
        "unit_price",
    ],
)
def test_reject_missing_required_field(dataset, field):
    items, _, _ = dataset
    del items[0][field]

    with pytest.raises(ValueError, match="Invalid fields"):
        validate_dataset(dataset)


def test_reject_unexpected_field(dataset):
    items, _, _ = dataset
    items[0]["line_total"] = Decimal("10.00")

    with pytest.raises(ValueError, match="Invalid fields"):
        validate_dataset(dataset)


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("order_item_id", None, "Invalid order item ID"),
        ("order_item_id", "", "Invalid order item ID"),
        ("order_item_id", "OIT000000", "Invalid order item ID"),
        ("order_item_id", "OIT00001", "Invalid order item ID"),
        ("order_item_id", "INVALID", "Invalid order item ID"),
        ("order_item_id", 123, "Invalid order item ID"),

        ("order_id", None, "Invalid order ID"),
        ("order_id", "INVALID", "Invalid order ID"),
        ("order_id", "ORD000000", "Invalid order ID"),
        ("order_id", "ORD999999", "Unknown order ID"),

        ("product_id", None, "Invalid product ID"),
        ("product_id", "INVALID", "Invalid product ID"),
        ("product_id", "PROD99999", "Unknown product ID"),

        ("quantity", None, "Invalid quantity"),
        ("quantity", True, "Invalid quantity"),
        ("quantity", 0, "Invalid quantity"),
        ("quantity", -1, "Invalid quantity"),
        ("quantity", 5, "Invalid quantity"),
        ("quantity", 1.0, "Invalid quantity"),
        ("quantity", "1", "Invalid quantity"),

        ("unit_price", None, "Invalid unit price"),
        ("unit_price", 10.0, "Invalid unit price"),
        ("unit_price", "10.00", "Invalid unit price"),
        ("unit_price", Decimal("-1.00"), "Invalid unit price"),
        ("unit_price", Decimal("NaN"), "Invalid unit price"),
        ("unit_price", Decimal("Infinity"), "Invalid unit price"),
        ("unit_price", Decimal("10.001"), "Invalid unit price"),
        (
            "unit_price",
            Decimal("10000000000.00"),
            "Invalid unit price",
        ),
        (
            "unit_price",
            Decimal("11.00"),
            "Transaction price does not match",
        ),
    ],
)
def test_reject_invalid_item_values(
    dataset,
    field,
    value,
    message,
):
    items, _, _ = dataset
    items[0][field] = value

    with pytest.raises(ValueError, match=message):
        validate_dataset(dataset)


def test_reject_duplicate_item_id(dataset):
    items, _, _ = dataset

    items[1]["order_item_id"] = items[0]["order_item_id"]

    with pytest.raises(
        ValueError,
        match="Duplicate order item ID",
    ):
        validate_dataset(dataset)


def test_reject_duplicate_order_product_pair(dataset):
    items, _, _ = dataset

    items.append({
        **items[0],
        "order_item_id": "OIT000003",
    })

    with pytest.raises(
        ValueError,
        match="Duplicate order-product pair",
    ):
        validate_dataset(dataset)


def test_reject_inactive_product(dataset):
    _, _, products = dataset
    products[0]["is_active"] = False

    with pytest.raises(ValueError, match="Inactive product"):
        validate_dataset(dataset)


def test_reject_product_created_after_order(dataset):
    _, _, products = dataset

    products[0]["created_at"] = datetime(
        2026, 7, 1,
        tzinfo=timezone.utc,
    )

    with pytest.raises(
        ValueError,
        match="Product created after order date",
    ):
        validate_dataset(dataset)


def test_accept_product_created_at_order_time(dataset):
    _, orders, products = dataset

    products[0]["created_at"] = orders[0]["order_date"]

    validate_dataset(dataset)


def test_reject_order_without_items(dataset):
    items, _, _ = dataset
    items.pop()

    with pytest.raises(
        ValueError,
        match="Orders without items",
    ):
        validate_dataset(dataset)


def test_reject_more_than_five_item_lines(dataset):
    items, _, products = dataset

    for number, product in enumerate(products[1:], start=3):
        items.append({
            "order_item_id": f"OIT{number:06d}",
            "order_id": "ORD000001",
            "product_id": product["product_id"],
            "quantity": 1,
            "unit_price": product["unit_price"],
        })

    with pytest.raises(
        ValueError,
        match="Too many item lines",
    ):
        validate_dataset(dataset)


def test_accept_exactly_five_item_lines(dataset):
    items, _, products = dataset

    for number, product in enumerate(
        products[1:5],
        start=3,
    ):
        items.append({
            "order_item_id": f"OIT{number:06d}",
            "order_id": "ORD000001",
            "product_id": product["product_id"],
            "quantity": 1,
            "unit_price": product["unit_price"],
        })

    validate_dataset(dataset)


def test_reject_duplicate_order_references(dataset):
    _, orders, _ = dataset
    orders.append(orders[0].copy())

    with pytest.raises(
        ValueError,
        match="Duplicate order ID",
    ):
        validate_dataset(dataset)


def test_reject_duplicate_product_references(dataset):
    _, _, products = dataset
    products.append(products[0].copy())

    with pytest.raises(
        ValueError,
        match="Duplicate product ID",
    ):
        validate_dataset(dataset)


def test_reject_empty_order_references(dataset):
    _, orders, _ = dataset
    orders.clear()

    with pytest.raises(
        ValueError,
        match="No order records",
    ):
        validate_dataset(dataset)


def test_reject_empty_product_references(dataset):
    _, _, products = dataset
    products.clear()

    with pytest.raises(
        ValueError,
        match="No product records",
    ):
        validate_dataset(dataset)


def test_validator_does_not_modify_inputs(dataset):
    original = tuple(
        [row.copy() for row in records]
        for records in dataset
    )

    validate_dataset(dataset)

    assert dataset == original