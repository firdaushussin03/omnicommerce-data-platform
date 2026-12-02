from sqlalchemy import bindparam, text
from sqlalchemy.engine import Engine

from validate_products import validate_products


SELECT_EXISTING_PRODUCTS = text(
    """
    SELECT
        product_id,
        sku,
        product_name,
        unit_price,
        is_active,
        created_at,
        updated_at
    FROM public.products
    WHERE product_id IN :product_ids
    """
).bindparams(
    bindparam(
        "product_ids",
        expanding=True,
    )
)


INSERT_PRODUCTS = text(
    """
    INSERT INTO public.products (
        product_id,
        sku,
        product_name,
        unit_price,
        is_active,
        created_at,
        updated_at
    )
    VALUES (
        :product_id,
        :sku,
        :product_name,
        :unit_price,
        :is_active,
        :created_at,
        :updated_at
    )
    """
)


def load_products(
    engine: Engine,
    products: list[dict],
    batch_size: int = 1000,
) -> dict[str, int]:

    if (
        type(batch_size) is not int
        or batch_size <= 0
    ):
        raise ValueError(
            "Batch size must be a positive integer."
        )

    validate_products(products)

    inserted = 0
    skipped = 0

    if not products:

        return {
            "inserted": inserted,
            "skipped": skipped,
        }

    with engine.begin() as connection:

        for start in range(
            0,
            len(products),
            batch_size,
        ):

            batch = products[
                start:start + batch_size
            ]

            product_ids = [
                product["product_id"]
                for product in batch
            ]

            existing_rows = connection.execute(
                SELECT_EXISTING_PRODUCTS,
                {"product_ids": product_ids},
            ).mappings().all()

            existing_products = {
                row["product_id"]: dict(row)
                for row in existing_rows
            }

            new_products = []

            for product in batch:

                product_id = product["product_id"]

                existing = existing_products.get(
                    product_id
                )

                if existing is None:

                    new_products.append(product)

                elif existing == product:

                    skipped += 1

                else:

                    raise ValueError(
                        f"Conflicting product data: "
                        f"{product_id}"
                    )

            if new_products:

                connection.execute(
                    INSERT_PRODUCTS,
                    new_products,
                )

                inserted += len(new_products)

    return {
        "inserted": inserted,
        "skipped": skipped,
    }