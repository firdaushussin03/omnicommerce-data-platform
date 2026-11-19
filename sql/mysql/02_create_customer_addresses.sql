
CREATE TABLE IF NOT EXISTS customer_addresses (
    address_id VARCHAR(20) PRIMARY KEY,

    customer_id VARCHAR(20) NOT NULL,

    city VARCHAR(100) NOT NULL,

    state VARCHAR(100) NOT NULL,

    postcode VARCHAR(10) NOT NULL,

    CONSTRAINT fk_addresses_customer
        FOREIGN KEY (customer_id)
        REFERENCES customers(customer_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_address_city
        CHECK (TRIM(city) <> ''),

    CONSTRAINT chk_address_state
        CHECK (TRIM(state) <> ''),

    CONSTRAINT chk_address_postcode
        CHECK (TRIM(postcode) <> '')
);
