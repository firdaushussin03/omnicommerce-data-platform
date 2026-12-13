BEGIN;

SET LOCAL lock_timeout = '5s';


-- 01. Verify the database environment.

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
    )
    THEN
        RAISE EXCEPTION
            'Unsafe database target. Index migration cancelled.';
    END IF;
END;
$$;


-- 02. Support customer order history.

CREATE INDEX idx_orders_customer_date
ON public.orders (
    customer_id,
    order_date DESC
);


-- 03. Support incremental extraction and pagination.

CREATE INDEX idx_orders_updated_id
ON public.orders (
    updated_at,
    order_id
);


-- 04. Support pending-order operational queries.

CREATE INDEX idx_orders_pending
ON public.orders (order_id)
WHERE order_status = 'PENDING';


-- 05. Refresh planner statistics.

ANALYZE public.orders;


-- 06. Persist the schema changes.

COMMIT;