-- Run only through scripts/admin/001_source_accounts.py after identity checks.
-- Each line is a separate table-scoped grant. No schema-wide privileges.
GRANT SELECT, INSERT ON omnicommerce_crm.customers TO 'oc_crm_app'@'%';
GRANT SELECT, INSERT ON omnicommerce_crm.customer_addresses TO 'oc_crm_app'@'%';
GRANT SELECT ON omnicommerce_crm.customers TO 'oc_crm_ingest'@'%';
GRANT SELECT ON omnicommerce_crm.customer_addresses TO 'oc_crm_ingest'@'%';
