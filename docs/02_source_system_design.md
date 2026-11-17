
# OmniCommerce — Source System Design

## 1. Objective

Design independent operational source systems that
generate realistic data for our cloud data platform.

## 2. CRM System — MySQL

### customers
- customer_id: Primary key
- full_name
- email: Unique
- created_at

### customer_addresses
- address_id: Primary key
- customer_id: Foreign key to customers
- city
- state
- postcode

Relationship:
One customer can have multiple addresses.

## 3. E-commerce System — PostgreSQL

### products
- product_id: Primary key
- sku: Unique
- product_name
- unit_price

### orders
- order_id: Primary key
- customer_id: External CRM reference
- order_date
- order_status

### order_items
- order_item_id: Primary key
- order_id: Foreign key to orders
- product_id: Foreign key to products
- quantity
- unit_price: Price at purchase time

### payments
- payment_id: Primary key
- order_id: Foreign key to orders
- amount
- payment_status

Relationships:
- One order can contain multiple order items.
- One product can appear in multiple order items.
- One order can have multiple payment attempts.

## 4. Cross-System Relationships

orders.customer_id references customers.customer_id
in the separate CRM database.

This is a logical relationship, not a database
foreign key.

The data pipeline must validate these references.

## 5. Additional Sources

- Inventory: Daily Excel/CSV supplier files
- Logistics: REST API shipment information
- Customer Support: JSON, TXT, PDF
- Website Activity: Streaming events

## 6. Initial Data Quality Requirements

- Detect duplicate primary keys.
- Validate mandatory fields.
- Reject invalid quantities and prices.
- Detect missing customer references.
- Detect invalid product references.
- Validate payment status and amounts.

## 7. Next Steps

- Finalize database schemas and constraints.
- Create PostgreSQL and MySQL using Docker Compose.
- Generate realistic source data.
- Develop source-system validation tests.
