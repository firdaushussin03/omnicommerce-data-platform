-- DBeaver Community | PostgreSQL development | 127.0.0.1:5439
-- Use a fresh SQL editor for ecommerce_user. Run the identity check first.
-- For the toolbar plan, highlight only SELECT through the semicolon.
-- For actual measurements, highlight EXPLAIN through the semicolon and
-- execute that selection with Ctrl+Enter. Compare one plan at a time.
-- This file uses ordinary SQL and needs no psql commands or extensions.

-- P0. Expect omnicommerce_ecommerce and ecommerce_user.
SELECT current_database() AS database_name, current_user AS account_name,
       current_setting('server_version') AS server_version;

-- P1. Count matching attempts using only the order key. Check whether
-- the scan is index-only and how many heap fetches visibility checks need.
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
SELECT COUNT(*) AS attempts
FROM public.payments
WHERE order_id = 'ORD000007';

-- P2. Same filter and output grain. The sum also requires amount.
-- This is attempted value, including the failed attempt. It is not net paid.
-- The two RM 6.14 attempts together give RM 12.28 in the seed snapshot.
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
SELECT COUNT(*) AS attempts, SUM(amount) AS attempted_rm
FROM public.payments
WHERE order_id = 'ORD000007';

-- P3. Show how the same two rows contribute differently to the paid amount.
-- Compare the access method and the optional Sort node with P1 and P2.
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
SELECT payment_id, payment_status, payment_method, amount,
       CASE WHEN payment_status = 'PAID' THEN amount ELSE 0.00 END AS paid_rm
FROM public.payments
WHERE order_id = 'ORD000007'
ORDER BY payment_id;
