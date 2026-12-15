# Reconciliation and Data Quality Framework

## 1. Overview

OmniCommerce implements complementary reconciliation and
data quality workflows using an existing-stack-first approach.

- SQLAlchemy and SQL for consistent database extraction.
- Pandas for record-level and financial reconciliation.
- PyYAML for reconciliation configuration.
- Great Expectations for data quality validation.
- pytest for automated software verification.

The initial implementation supports the PostgreSQL order_items
dataset and provides reusable components for subsequent datasets.

## 2. Architecture

```text
PostgreSQL
    |
    v
Shared source access
    |
    v
SQLAlchemy extraction
    |
    +--------------------------+
    |                          |
    v                          v
SQL/Pandas reconciliation   Great Expectations
    |                          |
    v                          v
JSON reports                GX Data Docs
```

Reconciliation determines whether expected and actual datasets
agree. Data quality validation determines whether actual records
satisfy defined quality requirements.

A dataset may satisfy its quality requirements while failing
reconciliation.

## 3. Project Structure

```text
src/
├── source_access.py
├── reconciliation/
│   ├── __init__.py
│   ├── business_rules.py
│   ├── comparisons.py
│   ├── configuration.py
│   ├── engine.py
│   ├── extractors.py
│   ├── normalization.py
│   ├── reporting.py
│   ├── run_reconciliation.py
│   └── config/
│       └── order_items.yaml
└── validation/
    ├── __init__.py
    ├── runner.py
    └── expectations/
        ├── __init__.py
        └── order_items.py
```

### Component Responsibilities

| Component | Responsibility |
|---|---|
| source_access.py | Guarded database connections and transactions |
| comparisons.py | Generic record comparisons and grouped aggregation |
| normalization.py | Strict data type and precision preservation |
| configuration.py | YAML loading and configuration validation |
| extractors.py | Expected and actual dataset extraction |
| business_rules.py | Dataset-specific calculations and validation |
| engine.py | Reconciliation workflow orchestration |
| reporting.py | JSON reports and terminal summaries |
| run_reconciliation.py | Reconciliation CLI |
| config/order_items.yaml | Order item reconciliation contract |
| expectations/order_items.py | GX quality requirements |
| validation/runner.py | GX execution, Checkpoints and Data Docs |

## 4. Reconciliation Methodology

Expected order items are regenerated using the existing
deterministic generator with seed 42 and extracted parent references.

Actual order items are independently retrieved from PostgreSQL.

Related database queries execute within a REPEATABLE READ,
READ ONLY transaction with UTC timezone configuration.

The reconciliation workflow:

1. Loads and validates the YAML configuration.
2. Extracts parent references and stored records.
3. Regenerates the expected dataset.
4. Normalizes expected and actual records.
5. Compares unique keys and configured column values.
6. Calculates expected order totals using Pandas.
7. Compares expected totals against independent SQL aggregates.
8. Verifies dataset-level totals and initial snapshot controls.
9. Executes specialized business validation.
10. Generates a structured reconciliation report.

Financial values retain Decimal precision rather than being
converted into floating-point numbers.

### Reconciliation Checks

| Check | Purpose |
|---|---|
| row_count | Compare expected and actual populations |
| unique_non_null_keys | Verify valid reconciliation keys |
| key_coverage | Detect missing and unexpected records |
| column_equality | Detect modified record values |
| order_level_totals | Compare individual order aggregates |
| quantity_total | Compare total purchased units |
| monetary_total | Compare total merchandise value |
| initial_snapshot_controls | Verify initial synthetic baseline |
| stored_order_item_validation | Verify specialized business rules |

## 5. Great Expectations Validation

The validation framework uses GX Core 1.25.0.

Expectation definitions are version-controlled in Python.
GX generates its native configuration and runtime artifacts.

A native GX Checkpoint executes the validation and automatically
updates HTML Data Docs.

### Order Item Expectations

| Dimension | Requirement |
|---|---|
| Volume | Dataset contains at least one record |
| Schema | Exactly five required columns |
| Completeness | order_item_id is not null |
| Completeness | order_id is not null |
| Completeness | product_id is not null |
| Completeness | quantity is not null |
| Completeness | unit_price is not null |
| Uniqueness | order_item_id is unique |
| Validity | Quantity is between 1 and 4 |
| Validity | Unit price is nonnegative |

Specialized business rules, cross-system references and exact
financial comparisons remain the responsibility of SQL and Python
reconciliation components.

## 6. Execution

Run commands from the repository root.

### Start Development Services

```bash
docker compose up -d --wait
```

### Execute Reconciliation

```bash
PYTHONPATH=src .venv/bin/python \
  -m reconciliation.run_reconciliation \
  --dataset order_items
```

### Execute Data Quality Validation

```bash
PYTHONPATH=src .venv/bin/python \
  -m validation.runner \
  --dataset order_items
```

### Exit Codes

| Code | Meaning |
|---:|---|
| 0 | PASS |
| 1 | FAIL: Data discrepancies or quality violations |
| 2 | ERROR: Execution, configuration or reporting failure |

Inspect the exit code immediately after executing a command:

```bash
echo $?
```

## 7. Reports and Validation Evidence

Reconciliation reports are generated in:

```text
outputs/reconciliation/
```

Each execution receives a unique run ID and JSON report.

Great Expectations runtime artifacts and Data Docs are generated in:

```text
outputs/gx_validation/
```

Each GX execution receives a separate run directory.

Generated reports are excluded from version control.
Source code and Expectation definitions remain version-controlled.

## 8. Verified Results

Verification date: December 16, 2026 (Malaysia time).

| Metric | Result |
|---|---:|
| Parent orders | 100,000 |
| Parent products | 1,000 |
| Expected order items | 245,070 |
| Actual order items | 245,070 |
| Identical records | 245,070 |
| Modified records | 0 |
| Missing records | 0 |
| Unexpected records | 0 |
| Matching order totals | 100,000 |
| Total units | 347,701 |
| Merchandise value (RM) | 43,510,455.90 |
| Monetary difference (RM) | 0.00 |
| Reconciliation checks passed | 9/9 |
| GX Expectations passed | 10/10 |
| Reconciliation duration (seconds) | 7.5857 |
| GX validation duration (seconds) | 2.1446 |
| Unit tests passed | 556 |
| Integration tests passed | 156 |
| Total automated tests passed | 712 |

Both verification workflows returned exit code 0.

The reconciled merchandise value includes all order statuses
and does not represent collected revenue.

## 9. Automated Testing

The framework includes 105 additional automated tests.

| Component | Tests |
|---|---:|
| Record comparison | 16 |
| Normalization | 22 |
| Financial aggregation | 10 |
| Configuration | 26 |
| Reconciliation engine | 8 |
| Reporting | 4 |
| Reconciliation CLI | 6 |
| Great Expectations | 4 |
| Database integration | 9 |
| Total | 105 |

Run the complete regression suites:

```bash
docker compose -f compose.test.yaml up -d --wait

.venv/bin/python -m pytest tests/ -q

.venv/bin/python -m pytest integration_tests/ -q
```

The integration tests demonstrate that generic data quality checks
can pass while source-to-target reconciliation detects an incorrect
stored monetary value.

## 10. Engineering Trade-offs

The original standalone reconciliation script contained 315 lines.

The initial reusable reconciliation package contained 1,261 lines
before shared source access refactoring.

The completed reconciliation, validation and shared source access
implementation contains 1,580 lines, excluding automated tests.

The additional code provides explicit configuration validation,
normalization, reusable comparisons, structured reporting and
standardized execution interfaces.

The latest original reconciliation execution before refactoring
took 4.9047 seconds. The new framework performs additional
operations and is not currently faster.

These local execution measurements are not controlled benchmarks.

The primary objective is reuse and maintainability rather than
minimizing the total number of lines or execution time.

## 11. Limitations and Future Extensions

- Expected records are derived from the existing synthetic generator,
  not an independent external business system.
- Initial snapshot controls apply specifically to the initial seed.
- Exact historical price validation will require appropriate
  transaction-time reference data.
- The current framework supports order items only.
- Actual cross-dataset reuse will be evaluated during payment
  implementation.
- GX Data Docs are currently stored in separate run directories.
- Distributed reconciliation will use PySpark and Spark SQL during
  the relevant transformation phases.
- Warehouse reconciliation will use SQL and dbt Audit Helper.
- Pipeline orchestration and monitoring will be introduced during
  the Apache Airflow phase.
- DataComPy remains optional and is not currently required.