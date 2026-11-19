
CREATE TABLE IF NOT EXISTS customers (
    customer_id VARCHAR(20) PRIMARY KEY,

    full_name VARCHAR(150) NOT NULL,

    email VARCHAR(255) NOT NULL UNIQUE,

    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_customer_id_not_blank
        CHECK (TRIM(customer_id) <> ''),

    CONSTRAINT chk_customer_name_not_blank
        CHECK (TRIM(full_name) <> '')
);
