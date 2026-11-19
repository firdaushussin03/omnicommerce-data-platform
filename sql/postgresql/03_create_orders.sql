
CREATE TABLE IF NOT EXISTS public.orders (
    order_id VARCHAR(20) PRIMARY KEY,

    -- References customer_id in our separate MySQL CRM database.
    customer_id VARCHAR(20) NOT NULL,

    order_date TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    order_status VARCHAR(20) NOT NULL DEFAULT 'PENDING',

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_order_customer_id
        CHECK (TRIM(customer_id) <> ''),

    CONSTRAINT chk_order_status
        CHECK (
            order_status IN (
                'PENDING',
                'CONFIRMED',
                'SHIPPED',
                'DELIVERED',
                'CANCELLED'
            )
        )
);
