# CRM Source System — Implementation and Verification

## 1. Overview

The OmniCommerce CRM source system simulates customer and customer address records for a Malaysian e-commerce company.

The implementation uses MySQL 8.4, Python, Faker, SQLAlchemy, Docker Compose and pytest.

## 2. Database configuration

| Environment | Database | Host port |
|---|---|---:|
| Development | omnicommerce_crm | 3307 |
| Integration testing | omnicommerce_crm_test | 3308 |

The integration test database is isolated from the development database.

## 3. Dataset population

| Dataset | Target | Actual |
|---|---:|---:|
| Customers | 10,000 | 10,000 |
| Customer addresses | 12,000 | 12,000 |
| Total records | 22,000 | 22,000 |

The synthetic address generator assigns one address to every customer and an additional address to 20% of the customer population.

## 4. Engineering implementation

- Deterministic synthetic data generation.
- Malaysian customer naming patterns.
- Malaysian location reference data.
- Configurable generation volumes and loading batch sizes.
- Input and output data validation.
- Parameterized SQL statements.
- Transactional batch loading.
- Existing record conflict detection.
- Identical-batch idempotency.
- Primary key, unique and foreign key constraints.
- Isolated integration testing.
- Dependency-aware database seeding and test cleanup.

## 5. Automated testing results

| Test category | Passed | Failed |
|---|---:|---:|
| Unit tests | 94 | 0 |
| Integration tests | 23 | 0 |
| Total | 117 | 0 |

Integration tests verified database insertion, duplicate detection, foreign key enforcement, existing record conflict detection, transaction rollback and repeatable CRM seeding.

## 6. Full-scale seeding results

| Metric | First execution | Identical rerun |
|---|---:|---:|
| Customers inserted | 0 | 0 |
| Customers skipped | 10,000 | 10,000 |
| Addresses inserted | 12,000 | 0 |
| Addresses skipped | 0 | 12,000 |
| Total customer records | 10,000 | 10,000 |
| Total address records | 12,000 | 12,000 |

The existing customer records passed the compatibility preflight check before address loading.

## 7. SQL data quality verification

| Check | Actual result |
|---|---:|
| Duplicate customer IDs | 0 |
| Duplicate customer emails | 0 |
| Duplicate address IDs | 0 |
| Invalid customer records | 0 |
| Invalid address records | 0 |
| Orphan addresses | 0 |
| Customers without addresses | 0 |
| Customers with one address | 8,000 |
| Customers with two addresses | 2,000 |
| Invalid postcodes | 0 |
| Repeated customer locations | 0 |

Leading-zero postcodes were successfully preserved.

The reusable verification queries are located in:

`sql/mysql/validation/01_verify_crm_seed.sql`

## 8. Introductory SQL query optimization

Existing primary and secondary indexes were inspected using SHOW INDEX.

MySQL execution plans were investigated using EXPLAIN and EXPLAIN ANALYZE.

The experiment compared a selective customer ID lookup with a full table scan using IGNORE INDEX.

| Metric | Indexed lookup | Full table scan |
|---|---:|---:|
| Access type | ref | ALL |
| Estimated rows examined | 1 | 12,230 |
| Actual rows returned | 1 | 1 |
| Estimated execution cost | 0.35 | 1,247 |
| Measured iterator completion time | 7.83 ms | 10.30 ms |

The indexed lookup completed approximately 24% faster in terms of runtime reduction in this individual measurement. The full table scan processed 12,000 records.

Additional exercises verified primary key lookups, covering index access and filtering on an unindexed column.

These results demonstrate different database access strategies but do not establish a repeatable production performance benchmark.

The reusable execution-plan queries are located in:

`sql/mysql/validation/02_inspect_crm_query_plans.sql`

## 9. Known limitations

- The data is synthetic and does not represent actual Malaysian customer demographics.
- Location reference data is illustrative rather than independently certified.
- Customer and address loading operations use separate transactions.
- Concurrent seeding by multiple writers has not been verified.
- Idempotency has been verified for identical datasets, not arbitrary changes to generation parameters.
- The current SQL verification script reports results but does not automatically fail when a business rule is violated.
- SQL optimization measurements are based on individual executions, not repeated benchmarking.
- Cross-system customer references between MySQL and PostgreSQL remain to be validated.

## 10. Conclusion

The CRM source system has been successfully populated with 10,000 customers and 12,000 customer addresses.

Automated testing and database verification demonstrate that the implemented generators, validation functions and loaders produce consistent synthetic CRM datasets and support identical-rerun idempotency.

The CRM source system is ready to support subsequent e-commerce transaction generation and downstream batch ingestion development.