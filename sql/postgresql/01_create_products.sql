
CREATE TABLE IF NOT EXISTS public.products (
    product_id VARCHAR(20) PRIMARY KEY,

    sku VARCHAR(50) NOT NULL UNIQUE,

    product_name VARCHAR(200) NOT NULL,

    unit_price NUMERIC(12, 2) NOT NULL,

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_product_price
        CHECK (unit_price >= 0),

    CONSTRAINT chk_product_name
        CHECK (TRIM(product_name) <> ''),

    CONSTRAINT chk_product_sku
        CHECK (TRIM(sku) <> '')
);
