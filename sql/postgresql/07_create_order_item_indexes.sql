BEGIN;

SET LOCAL lock_timeout = '5s';


-- 01. Verify the intended database environment.

DO $$
BEGIN
    IF NOT (
        (
            current_database() = 'omnicommerce_ecommerce'
            AND current_user = 'ecommerce_user'
        )
        OR
        (
            current_database() = 'omnicommerce_ecommerce_test'
            AND current_user = 'ecommerce_test_user'
        )
    ) THEN
        RAISE EXCEPTION
            'Unexpected database identity for order item migration.';
    END IF;
END;
$$;


-- 02. Enforce distinct product lines within each order.
-- PostgreSQL automatically creates a supporting unique index.

ALTER TABLE public.order_items

ADD CONSTRAINT uq_order_items_order_product

UNIQUE (order_id, product_id);


-- 03. Support product-level filtering and aggregation.

CREATE INDEX idx_order_items_product

ON public.order_items (product_id);


-- 04. Refresh optimizer statistics.

ANALYZE public.order_items;


COMMIT;