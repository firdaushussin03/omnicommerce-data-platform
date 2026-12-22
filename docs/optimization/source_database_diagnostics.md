# Source database diagnostics and index decisions

OmniCommerce Data Platform · Steps 3.10.1–3.10.7 · 22 December 2026 · Local development, seed 42

## Decisions at a glance

| Workload | Evidence | Decision |
|---|---|---|
| Two customers and their addresses | Both queries used `fk_addresses_customer`. Only the address count was covered. | Keep the existing index. A single city-length query does not justify widening it. |
| Addresses by state | A temporary index reduced median count time from 2.7450 to 0.3585 ms. The median for full addresses went from 3.1550 to 3.5100 ms. | Leave the live table unchanged. Revisit if counts become frequent or the data distribution changes. |
| Payment history | One order matched two attempts. The count avoided heap fetches. Summing amounts required the table. Sorting the two details used 25 kB. | Keep `idx_payments_order`. No additional amount or sorting index is justified by this sample. |
| Pending payment queue | The existing partial index supports the oldest 50 pending attempts. | Retain `idx_payments_pending_created`. |
| Paid totals | Four aggregate calls consumed 224.880 ms across two controlled runs. | Track aggregate cost as data grows. A frequently repeated summary could justify precomputation after measuring freshness requirements. |
| Active products | The query needed 950 of 1,000 rows and scanned 14 pages. | Accept the sequential scan for this query. |

The evidence below separates the native plans captured in DBeaver, repeated trials on a temporary table and cumulative monitoring counters. Each answers a different question. Local timings are observations rather than service targets.

## 1. Scope and baseline

| Connection | Host and port | Database | Account from M0 or P0 | Server |
|---|---|---|---|---|
| CRM | `127.0.0.1:3307` | `omnicommerce_crm` | `crm_user@%` | MySQL 8.4.13 |
| E-commerce | `127.0.0.1:5439` | `omnicommerce_ecommerce` | `ecommerce_user` | PostgreSQL 17.11 (Debian 17.11-1.pgdg13+2) |

Connection settings identify the intended endpoints. M0 and P0 verified database, account and version. Check the selected host and port separately in the client.

| Database | Exact counts from the baseline |
|---|---|
| MySQL | 10,000 customers and 12,000 addresses. All 10,000 customers had addresses and zero addresses were orphaned. |
| PostgreSQL | 1,000 products, 100,000 orders, 245,070 item lines and 104,757 payment attempts. |

These counts describe the initial seed. An order can have multiple payment attempts. Equal row counts alone cannot establish field-level or monetary equality. See the [payment seed verification](../payment_seed_verification.md) for the separate reconciliation and permanent index checks.

### How to interpret the measurements

- Read the children of a plan before their parent. An aggregate can consume many matching rows and emit a single summary row.
- Estimates describe what the optimizer expected. Cost units are internal to each engine. Execution measurements here are milliseconds.
- MySQL `actual time=a..b` describes the time to first row and completion of that iterator, averaged per loop. Parent timings include child work. This guide quotes the last time at the root for single-loop comparisons.
- PostgreSQL `TIMING OFF` skips per-node clock measurements. Row counts, buffer counters and overall execution time are still available. Planning is reported separately.
- A native `EXPLAIN ANALYZE` executes the query and returns a plan. Run the underlying `SELECT` separately to inspect customer counts or ringgit amounts. The guide uses read-only SELECT statements for plans.

## 2. MySQL investigation

### 2.1 Performance Schema and sys

[03](../../sql/mysql/validation/03_inspect_crm_diagnostics.sql) showed Performance Schema enabled and the slow query log disabled. The CRM account could not see five monitoring objects through metadata. The observer in [04](../../sql/mysql/validation/04_inspect_crm_monitoring.sql) saw all five. This distinguishes a permissions limitation from a missing monitoring facility.

The observer checked `setup_consumers`, `events_statements_summary_by_digest`, `table_io_waits_summary_by_index_usage`, `sys.statement_analysis` and `sys.schema_index_statistics`. Global, thread, current-statement and digest consumers were enabled. SELECT and table handler instruments were enabled and timed. The lost-digest counter was zero. No grants or counter resets were needed.

The [05 probe](../../sql/mysql/validation/05_probe_crm_workload.sql) ran the same address-count join three times as `crm_user`. An observer using `sys` captured counters before and after the probe.

| Observed counter | Before | After | Change |
|---|---:|---:|---:|
| Matching digest groups | 0 | 1 | +1 |
| Calls | 0 | 3 | +3 |
| Rows sent | 0 | 6 | +6 |
| Rows examined | 0 | 12 | +12 |
| Fetches through `customers.PRIMARY` | 140,000 | 140,006 | +6 |
| Fetches through `customer_addresses.fk_addresses_customer` | 36,002 | 36,008 | +6 |

Each request returned one row for `CUST00001` and one for `CUST00002`, each with one address. Four examined rows per call are consistent with two customers and two addresses. The measured digest time was 4.7839 ms in total, about 1.5946 ms per call. Index counters cover other sessions too. Use an idle environment and compare deltas. A repeated probe can reuse an existing digest group.

### 2.2 Temporary state-index experiment

[06](../../sql/mysql/validation/06_inspect_crm_state_plans.sql) found 16 distinct states. Selangor matched 1,586 of 12,000 addresses (13.22%). The persistent table used a scan. The question was whether a new index would benefit both a customer listing and a count.

[Script 20](../../scripts/verification/20_compare_crm_state_index.py) created a session-local copy, `oc_address_state_trial`, and added `idx_trial_state(state)` to that copy. It compared `IGNORE INDEX` with normal optimizer choice on the same copy. An available index was never forced. Both variants were checked against the source results before measurement, preserving duplicate rows. One warm-up per variant was discarded, followed by eight runs per variant in alternating order.

| Query | Trial index | Observed warm-up access | Min ms | Median ms | Max ms |
|---|---|---|---:|---:|---:|
| `SELECT *` | Ignored | Table scan and filter | 3.0300 | 3.1550 | 4.5600 |
| `SELECT *` | Available | Index lookup | 2.8700 | 3.5100 | 4.8000 |
| `COUNT(*)` | Ignored | Table scan and filter | 2.3900 | 2.7450 | 3.1700 |
| `COUNT(*)` | Available | Covering index lookup | 0.3210 | 0.3585 | 0.3950 |

The count saved 2.3865 ms per median execution, about 86.94%. The index supplied the matching keys. Full results also needed fields such as city and postcode from the clustered rows. Their median rose by 0.3550 ms (11.25%) and the observed ranges overlapped. This sample gives no consistent full-row advantage.

The script confirmed identical results, removed the temporary table explicitly and verified that live index definitions were unchanged. This trial measures a local copy with its own statistics. It does not estimate live write overhead, concurrency or performance across every state. A permanent index would also consume space and require maintenance on relevant writes. Reconsider it if monitoring shows material time spent on state counts.

### 2.3 Native DBeaver plans M1–M3

[MySQL inspection SQL](../../sql/mysql/validation/07_inspect_crm_dbeaver.sql) uses the permanent tables. These are individual observations.

| Plan | Address access | Estimated rows per lookup | Actual rows per loop × loops | Final output rows | Root time ms |
|---|---|---:|---|---:|---|
| M1, address count | Covering index lookup | 1.22 | 1 × 2 | 2 | 0.142–0.144 |
| M2, count and longest city length | Index lookup | 1.22 | 1 × 2 | 2 | 0.346–0.349 |

Both plans read two customer keys with a covering range scan on `PRIMARY`. A nested loop left join then looked up addresses through `fk_addresses_customer` once per customer. The group aggregate returned two customer groups. The left join keeps a customer even when there is no address and `COUNT(a.address_id)` would then return zero.

- **M1** used the address index alone for the requested columns. InnoDB stores the primary key `address_id` with each secondary index entry for `customer_id`.
- **M2** kept the same lookup key and added `MAX(CHAR_LENGTH(a.city))`. The address index lacks `city`. MySQL retrieved the clustered row to evaluate the city length and kept the largest length in each group. The customer side remained covered.
- The address iterator's final time averaged 0.0277 ms per lookup in M1 and 0.0868 ms in M2. The second query also evaluated an extra aggregate. A single pair cannot isolate the cost of accessing the clustered row.

**M3** counted Selangor addresses on the permanent table after cleanup.

| Node in data-flow order | Estimated rows | Actual rows | Actual time ms |
|---|---:|---:|---|
| Table scan | 12,230 | 12,000 | 0.361–7.22 |
| State filter | 1,223 | 1,586 | 0.430–8.52 |
| Aggregate | 1 | 1 | 8.63–8.63 |

The filter excluded 10,414 rows and returned 363 more matches than estimated. The aggregate emitted one row containing the count 1,586. MySQL rendered the count as `count(0)` because the constant is non-null for every matching row. The 8.63 ms observation belongs to the persistent table. Comparing it directly with 0.3585 ms on the temporary copy would mix environments and methods.

## 3. PostgreSQL investigation

### 3.1 Monitoring setup and data checks

The [12 baseline](../../sql/postgresql/validation/12_inspect_ecommerce_diagnostics.sql) showed activity and count tracking enabled, query IDs set to `auto`, I/O timing disabled, and no other client sessions at that instant. The server package contained `pg_stat_statements`, but the preload list was empty and the database had no extension installed.

Development [Compose](../../compose.yaml) now starts `ecommerce_db` with the following arguments under that service.

```yaml
command:
  - postgres
  - -c
  - shared_preload_libraries=pg_stat_statements
```

Recreating the PostgreSQL container retained `omnicommerce_ecommerce_postgres_data` at `/var/lib/postgresql/data`. The four counts still matched. The [09 migration](../../sql/postgresql/09_enable_pg_stat_statements.sql) installed the extension in `public`. Its second run skipped the existing extension. The working version was 1.11 with top-level tracking.

[13](../../sql/postgresql/validation/13_verify_pg_stat_statements.sql) verified that the specific probe's call count increased from 1 to 2 and found two attempts for `ORD000007`. The increase of one is the useful signal on later runs. The original absolute counters will change.

### 3.2 Table statistics and index use

[14](../../sql/postgresql/validation/14_inspect_postgresql_workload.sql) investigated a surprising baseline. The activity view reported `n_live_tup = 0` for products while the catalog estimate and exact count were both 1,000. The plan estimated 950 active products and returned 950, filtering 50. A sequential scan recorded 14 shared hits on a 14-page relation. The activity estimate alone could not establish an empty table or a planning problem. The reason for the zero was not established.

Check `pg_stat_user_tables` for table activity, `pg_stat_user_indexes` for cumulative index usage and `pg_stat_activity` for current sessions. An index with zero observed scans can still enforce uniqueness. For example, the original `products_sku_key` counter was zero. Removing that unique index would change the data contract.

### 3.3 Controlled payment workload

[15](../../sql/postgresql/validation/15_measure_payment_workload.sql) measured the difference between before and after counters by statement, database, user and execution level. It checked reset and entry changes. Each run included its first execution. No cache flush or statistics reset was performed.

| Query | Run | Calls | Rows returned | Total ms | Mean ms | Shared hits | Shared reads |
|---|---:|---:|---:|---:|---:|---:|---:|
| A · History for one order | 1 | 5 | 10 | 0.262 | 0.052 | 23 | 0 |
| A · History for one order | 2 | 5 | 10 | 0.120 | 0.024 | 23 | 0 |
| B · Oldest 50 pending | 1 | 3 | 150 | 5.792 | 1.931 | 154 | 2 |
| B · Oldest 50 pending | 2 | 3 | 150 | 0.396 | 0.132 | 156 | 0 |
| C · Paid summary | 1 | 2 | 2 | 179.544 | 89.772 | 2,643 | 393 |
| C · Paid summary | 2 | 2 | 2 | 45.336 | 22.668 | 3,036 | 0 |

All six checks passed with zero temporary blocks read or written. A returned two rows per call. B returned 50. C processed 94,364 paid attempts across 94,364 orders worth RM 41,031,813.04 and emitted one summary row per call. Returned rows alone say little about work performed.

The second C run recorded 3,036 hits compared with 2,643 hits plus 393 reads in the first run. Both counted 3,036 shared block accesses. More data was already in PostgreSQL shared buffers during the second run. Operating-system caching can serve a PostgreSQL read, and these counters cannot establish physical disk latency. Other run-to-run effects remain possible.

In the follow-up ranking, history ranked first by calls with 10 calls and 0.382 ms total. The paid summary ranked second by cumulative execution time with four calls and 224.880 ms. The ranking shows the top five by any of three metrics, so a missing row does not mean zero calls. The summary is the larger time consumer among the controlled queries. Assess the actual schedule and latency budget before adding infrastructure.

### 3.4 Native DBeaver plans P1–P3

[PostgreSQL inspection SQL](../../sql/postgresql/validation/16_inspect_ecommerce_dbeaver.sql) used the same order and `idx_payments_order(order_id)` throughout. Each scan estimated one attempt and found two in one loop.

| Plan | Access and final operation | Scan width estimate in bytes | Output rows | Execution hits at root | Planning ms | Execution ms |
|---|---|---:|---:|---:|---:|---:|
| P1 · Count | Index Only Scan, Aggregate | 0 | 1 | 4 | 1.850 | 0.374 |
| P2 · Count and sum | Index Scan, Aggregate | 6 | 1 | 4 | 0.088 | 0.061 |
| P3 · Attempt detail | Index Scan, Sort | 60 | 2 | 7 | 0.365 | 0.235 |

**P1.** The filter used the indexed order ID. Counting rows needed no additional payload from the scan, hence `width=0`. The aggregate produced an estimated eight-byte result. The visibility map allowed the scan to avoid visiting heap tuples, confirmed by `Heap Fetches: 0`. A later index-only scan can still need heap fetches after table changes.

**P2.** `SUM(amount)` needs a column absent from the index. The regular index scan located the two attempts and accessed heap data for their amounts. The aggregate emitted one row with two values. The higher estimated total cost of 8.45 versus 4.45 for P1 is an optimizer estimate. The actual measured execution was shorter in this sample. Planning also differed, and P1 recorded 94 planning hits. These are separate measurements. Cache state, first-use overhead or scheduling could influence such short runs. No single cause is established. For a performance comparison, warm both queries, alternate their order and collect repeated execution times with the same settings.

**P3.** The index groups attempts by order without guaranteeing order by `payment_id`. PostgreSQL sorted the two rows with an in-memory quicksort using 25 kB. The root's seven shared hits include the scan's four. Three additional hits occurred above the scan. The plan does not identify the exact pages responsible. Fourteen planning hits were reported separately.

**How to read buffers.** A shared hit counts an access satisfied in PostgreSQL shared buffers. A shared read counts a block brought into those buffers. Counts can include repeated access to a page. P1 and P2 both recorded four hits, which can involve different pages and different structures. The total at a parent already includes its children. None of P1–P3 reported a nonzero execution shared read.

### 3.5 Financial interpretation

The earlier history query returned the two rows below. P2 adds both amounts. P3 uses the payment status to calculate each row's paid contribution.

| Attempt | State | Method | Attempted RM | Paid RM |
|---|---|---|---:|---:|
| `PAY00000701` | FAILED | EWALLET | 6.14 | 0.00 |
| `PAY00000702` | PAID | FPX | 6.14 | 6.14 |
| Total | | | 12.28 | 6.14 |

A support agent investigating two attempts should see one successful payment. To verify the amounts directly, run this query on the development e-commerce connection.

```sql
SELECT COUNT(*) AS attempts,
       SUM(amount) AS attempted_rm,
       SUM(CASE WHEN payment_status = 'PAID' THEN amount ELSE 0.00 END) AS paid_rm
FROM public.payments
WHERE order_id = 'ORD000007';
```

The earlier [payment benchmark](../payment_seed_verification.md) measured history medians of 7.652 ms with only the primary key and 0.019 ms with both permanent index designs available. The queue medians were 5.885 and 0.018 ms respectively. The two secondary indexes added 3,224 kB. Those measurements used separate queries and a controlled baseline. P1–P3 examine how the requested columns affect the access path. Retain the existing indexes and keep the primary-key-only experiments separate from routine verification.

## 4. Reproduce the investigation

Use Bash in WSL from the project root. These commands assume the seeded development volumes, installed application dependencies and the existing development configuration. Keep other workload clients idle during counter measurements. Stop if a connection points to another environment. Avoid printing credentials or committing raw monitoring output.

### 4.1 Check the environment and define the clients

```bash
cd ~/projects/omnicommerce-data-platform
docker compose config --quiet
docker compose ps

run_ecommerce_diagnostic() {
    docker compose exec -T ecommerce_db psql -X \
        -U ecommerce_user -d omnicommerce_ecommerce \
        -v ON_ERROR_STOP=1 -P pager=off < "$1"
}

run_crm_diagnostic() {
    docker compose exec crm_db mysql -u crm_user -p --table \
        omnicommerce_crm -e "$(cat "$1")"
}

observe_crm_workload() {
    docker compose exec crm_db mysql -u root -p --table sys \
        -e "$(cat sql/mysql/validation/04_inspect_crm_monitoring.sql)"
}
```

Use the observer only for the local monitoring query, entering its password at the prompt. All application queries use the corresponding development account. The existing PostgreSQL development account reported superuser privileges. Dedicated application and ingestion roles are a separate readiness task.

### 4.2 PostgreSQL

For an existing installation, start with the baseline and check the preload and extension flags.

```bash
run_ecommerce_diagnostic sql/postgresql/validation/12_inspect_ecommerce_diagnostics.sql
```

**Setup only.** If the module still needs preloading, verify the Compose command, confirm the existing named volume and schedule the service restart. Preserve any other required preload libraries. Run the first command below only when that restart is needed. The second command installs the extension when absent on the preloaded server. It changes database metadata. Skip both commands on the verified installation.

```bash
docker compose up -d --no-deps --wait ecommerce_db
run_ecommerce_diagnostic sql/postgresql/09_enable_pg_stat_statements.sql
```

Use the same shell session for the checks. Scripts 13 and 15 contain `psql` client commands.

```bash
run_ecommerce_diagnostic sql/postgresql/validation/13_verify_pg_stat_statements.sql
run_ecommerce_diagnostic sql/postgresql/validation/14_inspect_postgresql_workload.sql
run_ecommerce_diagnostic sql/postgresql/validation/15_measure_payment_workload.sql
run_ecommerce_diagnostic sql/postgresql/validation/15_measure_payment_workload.sql
run_ecommerce_diagnostic sql/postgresql/validation/14_inspect_postgresql_workload.sql
```

Check both PASS messages in 13. For each execution of 15, verify three PASS rows and the printed payment figures separately. A REVIEW result can occur even if the client exits successfully. Check for concurrent calls, changed snapshots, statistics resets or evictions before interpreting the reported times.

### 4.3 MySQL

```bash
run_crm_diagnostic sql/mysql/validation/03_inspect_crm_diagnostics.sql
observe_crm_workload
run_crm_diagnostic sql/mysql/validation/05_probe_crm_workload.sql
observe_crm_workload
run_crm_diagnostic sql/mysql/validation/06_inspect_crm_state_plans.sql
.venv/bin/python scripts/verification/20_compare_crm_state_index.py
run_crm_diagnostic sql/mysql/validation/06_inspect_crm_state_plans.sql
```

Confirm `EXPECTED` on the CRM baseline. Compare the observer's raw counters around the three requests. Script 20 requires permission to create a temporary table and the original index baseline. It writes to its session-local copy and explicitly removes it. Inspect its equality and cleanup messages and confirm the persistent indexes again with 06. Never add the experimental index to the live table to reproduce the trial.

### 4.4 DBeaver Community on Windows with a WSL repository

Copy one file at a time to the Windows clipboard from WSL. Paste into a new SQL editor attached to the matching development connection before copying the next file.

```bash
clip.exe < sql/mysql/validation/07_inspect_crm_dbeaver.sql
```

Run M0 first. Confirm the database and account in section 1. Inspect M1, M2 and M3 individually.

```bash
clip.exe < sql/postgresql/validation/16_inspect_ecommerce_dbeaver.sql
```

Run P0 first, then inspect P1, P2 and P3 individually. For each statement, choose the appropriate operation.

| Question | Selection | Action |
|---|---|---|
| How does the client display the plan? | Only the `SELECT` through its semicolon | Explain Execution Plan |
| What did the native engine measure? | Complete `EXPLAIN` statement including its `SELECT` | Ctrl+Enter |
| What values were returned? | Only the `SELECT` | Ctrl+Enter |

For a terminal replay of the same native plans, use the functions from section 4.1.

```bash
run_crm_diagnostic sql/mysql/validation/07_inspect_crm_dbeaver.sql
run_ecommerce_diagnostic sql/postgresql/validation/16_inspect_ecommerce_dbeaver.sql
```

The historical measurements remain useful if a later optimizer chooses a different plan. Record the new version, indexes, data counts and current statistics before drawing conclusions. Avoid removing installed indexes or resetting global counters to recreate an old result.

## 5. References

- MySQL 8.4 · [EXPLAIN ANALYZE and iterator timing](https://dev.mysql.com/doc/refman/8.4/en/explain.html) and [InnoDB index storage](https://dev.mysql.com/doc/refman/8.4/en/innodb-index-types.html)
- PostgreSQL 17 · [EXPLAIN options and buffers](https://www.postgresql.org/docs/17/sql-explain.html), [index-only scans](https://www.postgresql.org/docs/17/indexes-index-only-scans.html) and [pg_stat_statements](https://www.postgresql.org/docs/17/pgstatstatements.html)
