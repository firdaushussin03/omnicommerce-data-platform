-- Run only through scripts/admin/001_source_accounts.py in its transaction.
GRANT CONNECT ON DATABASE omnicommerce_ecommerce TO oc_ecommerce_app, oc_ecommerce_ingest;
GRANT USAGE ON SCHEMA public TO oc_ecommerce_app, oc_ecommerce_ingest;
GRANT SELECT, INSERT ON TABLE public.products, public.orders, public.order_items, public.payments TO oc_ecommerce_app;
GRANT SELECT ON TABLE public.products, public.orders, public.order_items, public.payments TO oc_ecommerce_ingest;
ALTER ROLE oc_ecommerce_ingest IN DATABASE omnicommerce_ecommerce SET default_transaction_read_only = on;
