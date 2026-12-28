-- PostgreSQL development | DBeaver | Run each SELECT separately.
-- 1. Stop if this is not omnicommerce_ecommerce on your development connection.
SELECT current_database() AS database_name, current_user AS account_name;

-- 2. One row per attempt. Compare the five columns with the notebook.
SELECT payment_id, order_id, payment_method, payment_status, amount
FROM public.payments
WHERE order_id = 'ORD000007'
ORDER BY payment_id;

-- 3. Recompute the finance controls. An empty source must fail.
WITH attempts AS (
    SELECT payment_id, payment_method, payment_status, amount
    FROM public.payments
    WHERE order_id = 'ORD000007'
)
SELECT
    COUNT(*) AS attempts,
    COUNT(DISTINCT payment_id) AS distinct_attempts,
    SUM(amount) AS attempted_rm,
    SUM(CASE WHEN payment_status = 'PAID' THEN amount ELSE 0.00 END) AS paid_rm,
    CASE WHEN COUNT(*) = 2
         AND SUM(CASE WHEN payment_id = 'PAY00000701'
                      AND payment_method = 'EWALLET' AND payment_status = 'FAILED'
                      AND amount = 6.14 THEN 1 ELSE 0 END) = 1
         AND SUM(CASE WHEN payment_id = 'PAY00000702'
                      AND payment_method = 'FPX' AND payment_status = 'PAID'
                      AND amount = 6.14 THEN 1 ELSE 0 END) = 1
         THEN 'MATCH' ELSE 'REVIEW' END AS seed_check
FROM attempts;
