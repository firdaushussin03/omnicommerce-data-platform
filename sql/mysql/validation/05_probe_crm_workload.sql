-- Run as crm_user on development crm_db with omnicommerce_crm selected.
-- Three separate top-level SELECTs model three identical client requests.
-- Preserve the alias oc_probe_addresses so 04 can find the normalized digest.
START TRANSACTION READ ONLY;

SELECT DATABASE() AS application_db, CURRENT_USER() AS application_account;

SELECT c.customer_id, COUNT(a.address_id) AS oc_probe_addresses
FROM omnicommerce_crm.customers AS c
LEFT JOIN omnicommerce_crm.customer_addresses AS a
  ON a.customer_id = c.customer_id
WHERE c.customer_id IN ('CUST00001', 'CUST00002')
GROUP BY c.customer_id
ORDER BY c.customer_id;

SELECT c.customer_id, COUNT(a.address_id) AS oc_probe_addresses
FROM omnicommerce_crm.customers AS c
LEFT JOIN omnicommerce_crm.customer_addresses AS a
  ON a.customer_id = c.customer_id
WHERE c.customer_id IN ('CUST00001', 'CUST00002')
GROUP BY c.customer_id
ORDER BY c.customer_id;

SELECT c.customer_id, COUNT(a.address_id) AS oc_probe_addresses
FROM omnicommerce_crm.customers AS c
LEFT JOIN omnicommerce_crm.customer_addresses AS a
  ON a.customer_id = c.customer_id
WHERE c.customer_id IN ('CUST00001', 'CUST00002')
GROUP BY c.customer_id
ORDER BY c.customer_id;

COMMIT;
