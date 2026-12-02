# E-commerce Product Catalogue — Implementation and Verification

## 1. Overview

The OmniCommerce product catalogue simulates products for a
Malaysian e-commerce company using PostgreSQL, Python,
SQLAlchemy, Psycopg, Docker Compose and pytest.

## 2. Database environments

| Environment | Database | Host port |
|---|---|---:|
| Development | omnicommerce_ecommerce | 5439 |
| Integration testing | omnicommerce_ecommerce_test | 5440 |

The PostgreSQL integration test environment is isolated from
the development database and MySQL CRM database.

## 3. Dataset population

| Metric | Actual result |
|---|---:|
| Available product combinations | 1,280 |
| Generated products | 1,000 |
| Stored products | 1,000 |
| Unique product IDs | 1,000 |
| Unique SKUs | 1,000 |
| Unique product names | 1,000 |
| Active products | 950 |
| Inactive products | 50 |
| Minimum price (MYR) | 2.37 |
| Maximum price (MYR) | 1970.20 |

## 4. Product category distribution

| SKU prefix | Products |
|---|---:|
| BEAU | 126 |
| ELEC | 122 |
| FASH | 127 |
| GROC | 128 |
| HOME | 123 |
| MOBI | 116 |
| SPOR | 131 |
| STAT | 127 |
| Total | 1,000 |

## 5. Engineering implementation

- Reusable MySQL and PostgreSQL configuration.
- Curated synthetic product reference dataset.
- Deterministic product IDs and SKUs.
- Prefix-stable product generation.
- Decimal-based monetary values.
- Timezone-aware timestamps.
- Independent runtime data validation.
- Parameterized transactional database loading.
- Existing record conflict detection.
- Identical-rerun idempotency.
- Dataset growth and shrink protection.
- Explicit database target verification.
- Isolated PostgreSQL integration testing.
- End-to-end command-line seeding tests.

## 6. Automated testing

| Test category | Passed | Failed |
|---|---:|---:|
| Unit tests | 163 | 0 |
| MySQL integration tests | 23 | 0 |
| PostgreSQL integration tests | 19 | 0 |
| Total | 205 | 0 |

Integration tests verified database connectivity, financial
precision, timestamp preservation, unique constraint
enforcement, transaction rollback, idempotency and
environment protection.

## 7. Full-scale seeding

| Metric | First execution | Identical rerun |
|---|---:|---:|
| Inserted | 1,000 | 0 |
| Skipped | 0 | 1,000 |
| Database total | 1,000 | 1,000 |
| Active products | 950 | 950 |
| Inactive products | 50 | 50 |

Both executions used a product count of 1,000, random seed
42 and a loading batch size of 250.

## 8. Data quality verification

The reusable SQL verification script is located at:

sql/postgresql/validation/01_verify_products.sql

Comprehensive SQL verification: Pending final execution.

Full-record reconciliation: Pending final execution.

## 9. Known limitations

- Product names, brands and prices are synthetic.
- The reference dataset supports 1,280 combinations.
- Product categories are encoded in SKU prefixes.
- Concurrent loading by multiple writers is not verified.
- Existing product changes are rejected rather than updated.
- Product lifecycle history is not yet simulated.
- Global normalized product-name uniqueness is not enforced
  by a database constraint.
- Preflight and loading use separate transactions.
- Post-load verification occurs after the loading transaction
  commits.
- Production-scale performance has not been benchmarked.

## 10. Conclusion

The PostgreSQL product catalogue has been successfully
populated with 1,000 synthetic products.

Automated tests and full-scale seeding results demonstrate
deterministic generation, transactional loading and
identical-rerun idempotency.

The product catalogue is ready to support subsequent
order item generation.