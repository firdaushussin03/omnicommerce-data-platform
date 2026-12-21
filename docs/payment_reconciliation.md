# Reconcile the initial payment snapshot

## Scope

Compare attempts regenerated from the current order baskets using seed 42
with rows committed to PostgreSQL. The same CLI, input normalization,
comparison functions, report writer and exit codes serve order items and
payments. The payment checks apply to the initial seed. Revisit the fixed
controls before population expansion or legitimate status changes.

An empty payment table is valid input for a pre-load comparison. The current
development snapshot is already populated. Keep the stored payments intact.
All development queries in this workflow are read-only. The payment reconciliation tests use a guarded PostgreSQL test fixture.
The full integration suite also uses the isolated CRM test service.

## Run in WSL

Run the following from the repository root with the existing virtual
environment. The first block reads development. The second block uses the
isolated test services.

```bash
docker compose up -d --wait
.venv/bin/python scripts/verification/19_inspect_payment_snapshot.py
PYTHONPATH=src .venv/bin/python -m reconciliation.run_reconciliation --dataset order_items
echo $?
PYTHONPATH=src .venv/bin/python -m reconciliation.run_reconciliation --dataset payments
echo $?
```

Each reconciliation CLI invocation creates a JSON file in
`outputs/reconciliation/`. The terminal prints the report path. Both
datasets should return exit code 0 for the verified initial load.

Run the regression checks separately. The integration fixtures write to the
test database.

```bash
docker compose -f compose.test.yaml up -d --wait
.venv/bin/python -m pytest tests/test_payment_snapshot.py tests/test_reconciliation_*.py -q
.venv/bin/python -m pytest integration_tests/test_reconciliation_payments.py -v
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m pytest integration_tests/ -q
```

| Exit code | Meaning |
| --- | --- |
| 0 | Every required reconciliation check passed |
| 1 | The comparison ran and found a discrepancy |
| 2 | Execution error, such as a configuration, connection or report failure |

Before loading, expect exit 0 for the verified order items and 1 for
payments. A payment exit of 2 requires investigation. Never treat an
unavailable database as an empty table.

## How the payment run works

1. The registered YAML specifies an attempt key and six comparison fields.
   The configuration validator rejects unregistered sources, missing checks,
   nullable payment fields and changes to the key or declared types.
2. A shared, identity-checked, read-only PostgreSQL transaction uses UTC and
   repeatable read. Three queries capture order baskets, stored attempts
   and payment totals by order. The last query groups payments separately
   so that order items cannot multiply payment amounts during a join.
3. After the transaction ends, the generator reconstructs expected attempts
   from the captured references. The engine normalizes both sides and
   compares them using payment_id. Repeated order_id values are valid.
4. Pandas aggregates the expected attempts by order. The engine compares
   these to PostgreSQL totals, checks raw status counts and money, compares
   both populations with fixed seed controls, then validates stored attempts
   against their parent orders.
5. The CLI writes a report with exact decimal strings. A duplicate key or
   invalid input can stop dependent checks. Inspect both input_contract and
   not_run when diagnosing a failure.

## Interpret the historical pre-load report

| Check | Before loading |
| --- | --- |
| row_count | FAIL with 104,757 expected and zero stored |
| unique_non_null_keys | PASS if the expected keys are valid. There are no stored keys to violate the rule |
| key_coverage | FAIL with 104,757 missing and zero unexpected attempts |
| column_equality | PASS with compared equal to zero. No shared keys means no field comparisons |
| order_level_totals | FAIL with 100,000 missing order groups |
| status_totals | FAIL with no stored status groups |
| financial_totals | FAIL with an expected-minus-stored net gap of RM 41,031,813.04 |
| initial_snapshot_controls | FAIL because the stored population differs from the seed controls |
| stored_payment_validation | FAIL on the first order missing its required attempt |

After the full load, the same command passed all nine checks with
104,757 identical attempts, 100,000 matching order groups, no missing or
unexpected keys, zero modified attempts and a net paid difference of RM 0.00.

The stored-data GX suite checks the schema, allowed values and other quality
rules independently of the expected rows. An allowed change from FPX to CARD
can satisfy GX while failing the field comparison.

```bash
PYTHONPATH=src .venv/bin/python -m validation.runner --dataset payments --source stored
```

For observed run IDs, timings and post-index results, see the
[payment seed verification report](payment_seed_verification.md).

## Financial interpretation

For ORD000007 the failed RM 6.14 attempt followed by a successful RM 6.14
retry gives RM 12.28 attempted and RM 6.14 net paid. A fully refunded
attempt contributes to gross captured and refunds once each. Only PAID
contributes to net paid in this latest-state model.

| Control | Initial expected amount (RM) |
| --- | ---: |
| Attempted | 45,551,780.48 |
| Gross captured | 41,932,744.29 |
| Fully refunded | 900,931.25 |
| Net paid | 41,031,813.04 |

Two payments can differ by plus and minus one sen while the grand total
still agrees. The integration test checks that row and order comparisons
catch both errors.

This verifies the stored synthetic seed. Payment gateway behaviour and
historical state transitions are outside the scope of the comparison.
