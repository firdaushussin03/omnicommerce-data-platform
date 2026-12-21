-- Local development and isolated test databases only.
-- Run the complete file using psql with ON_ERROR_STOP=1.
-- Standard index builds block payment writes until COMMIT.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '120s';

-- 01. Match the database and role as a pair.
DO $guard$
BEGIN
    IF NOT (
        (current_database() = 'omnicommerce_ecommerce'
         AND current_user = 'ecommerce_user')
        OR
        (current_database() = 'omnicommerce_ecommerce_test'
         AND current_user = 'ecommerce_test_user')
    ) THEN
        RAISE EXCEPTION 'Unexpected database identity for payment index migration.';
    END IF;
END;
$guard$;

-- 02. Payment history and ordered input for the reconciliation GROUP BY.
-- Multiple attempts may belong to the same order.
CREATE INDEX IF NOT EXISTS idx_payments_order
    ON public.payments (order_id);

-- 03. Retrieve the oldest pending attempts, with a stable tie breaker.
CREATE INDEX IF NOT EXISTS idx_payments_pending_created
    ON public.payments (created_at, payment_id)
    WHERE payment_status = 'PENDING';

-- 04. IF NOT EXISTS only checks a name. Reject an incompatible existing
-- definition inside the transaction, before committing either new index.
DO $verify$
DECLARE
    matched integer;
BEGIN
    SELECT COUNT(*) INTO matched
    FROM pg_index AS i
    JOIN pg_class AS c ON c.oid = i.indexrelid
    JOIN pg_am AS am ON am.oid = c.relam
    WHERE i.indrelid = 'public.payments'::regclass
      AND am.amname = 'btree'
      AND i.indisvalid AND i.indisready AND i.indislive
      AND NOT i.indisunique
      AND i.indexprs IS NULL
      AND i.indnatts = i.indnkeyatts
      AND (
          (c.relname = 'idx_payments_order'
           AND i.indnkeyatts = 1
           AND pg_get_indexdef(i.indexrelid, 1, true) = 'order_id'
           AND i.indoption[0] = 0
           AND i.indpred IS NULL)
          OR
          (c.relname = 'idx_payments_pending_created'
           AND i.indnkeyatts = 2
           AND pg_get_indexdef(i.indexrelid, 1, true) = 'created_at'
           AND pg_get_indexdef(i.indexrelid, 2, true) = 'payment_id'
           AND i.indoption[0] = 0 AND i.indoption[1] = 0
           -- PostgreSQL renders VARCHAR equality with implicit text casts.
           AND pg_get_expr(i.indpred, i.indrelid)
               ~ '^[(]*payment_status[)]*(::text)? = ''PENDING''(::text)?[)]*$')
      );

    IF matched <> 2 THEN
        RAISE EXCEPTION 'Payment index definitions differ. Inspect public.payments before retrying.';
    END IF;
END;
$verify$;

-- 05. Refresh planner statistics after index creation.
ANALYZE public.payments;

COMMIT;
