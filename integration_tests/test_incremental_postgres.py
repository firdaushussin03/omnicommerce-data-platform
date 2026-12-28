"""Live PostgreSQL changes only inside the project's isolated test services."""

import pytest

from ingestion.checkpoints import initialize, latest, transaction
from ingestion.incremental import run_incremental, verify_history
from ingestion.records import CheckFailed
from ingestion.snapshot import run_full
from test_full_ingestion_databases import test_sessions  # noqa: F401 (shared pytest fixture)


@pytest.fixture
def scenario(test_sessions, tmp_path):
    engines, session = test_sessions
    with engines["crm"].begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO customers (customer_id, full_name, email)
            VALUES ('CUST00001','Fixture','fixture@example.com')
        """)
        conn.exec_driver_sql("""
            INSERT INTO customer_addresses (address_id,customer_id,city,state,postcode)
            VALUES ('ADR000001','CUST00001','Kangar','Perlis','01000')
        """)
    pg = engines["ecommerce"]
    with pg.begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO public.products (product_id,sku,product_name,unit_price)
            VALUES ('PROD00001','PEN-00001','Pen',6.14)
        """)
        conn.exec_driver_sql("""
            INSERT INTO public.orders (order_id,customer_id,order_status,order_date,updated_at)
            VALUES ('ORD000007','CUST00001','PENDING','2026-01-02 00:00Z','2026-01-02 00:00Z')
        """)
        conn.exec_driver_sql("""
            INSERT INTO public.order_items (order_item_id,order_id,product_id,quantity,unit_price)
            VALUES ('OIT000001','ORD000007','PROD00001',1,6.14)
        """)
        conn.exec_driver_sql("""
            INSERT INTO public.payments
                (payment_id,order_id,amount,payment_method,payment_status,created_at,updated_at)
            VALUES ('PAY00000701','ORD000007',6.14,'FPX','PENDING',
                    '2026-01-02 00:00Z','2026-01-02 00:00Z')
        """)
    raw, reports = tmp_path / "raw", tmp_path / "reports"
    run_full("base", raw=raw, reports=reports, session=session)
    initialize(raw, "base")

    def run(name, hours=24):
        return run_incremental(name, 1, hours, raw=raw, reports=reports, session=session)

    return pg, run, raw


def test_live_tie_update_late_arrival_and_replay(scenario):
    pg, run, raw = scenario
    assert run("first")["datasets"]["payments"]["compared"] == 0
    with pg.begin() as conn:
        conn.exec_driver_sql("""
            UPDATE public.orders SET order_status='CONFIRMED', updated_at='2026-01-02 01:00Z'
            WHERE order_id='ORD000007'
        """)
        conn.exec_driver_sql("""
            UPDATE public.payments SET payment_status='PAID', updated_at='2026-01-02 01:00Z'
            WHERE payment_id='PAY00000701'
        """)
        conn.exec_driver_sql("""
            INSERT INTO public.orders (order_id,customer_id,order_date,updated_at)
            VALUES ('ORD000006','CUST00001','2026-01-01 23:00Z','2026-01-01 23:00Z'),
                   ('ORD000008','CUST00001','2026-01-02 01:00Z','2026-01-02 01:00Z')
        """)
    delta = run("changes")["datasets"]
    orders, payments = delta["orders"], delta["payments"]
    assert (orders["new"], orders["updated"], orders["pages"]) == (2, 1, 3)
    assert orders["after"][1] == "ORD000008"
    assert payments["updated"] == 1
    assert payments["delta_controls"]["net_paid_rm"] == "6.14"
    assert orders["gx"][0]["passed"] == 9
    assert payments["gx"][0]["passed"] == 15
    repeat = run("repeat")
    assert all(info["compared"] == 0 for info in repeat["datasets"].values())
    assert verify_history(raw) == repeat
    print("PASS | 2 new orders, 1 updated order, 1 updated payment, 0 repeated changes")


def test_failed_second_window_rolls_back_first(scenario):
    pg, run, raw = scenario
    with pg.begin() as conn:
        conn.exec_driver_sql("""
            UPDATE public.orders SET updated_at='2026-01-02 02:00Z' WHERE order_id='ORD000007'
        """)
        conn.exec_driver_sql("""
            INSERT INTO public.orders (order_id,customer_id,order_status,order_date,updated_at)
            VALUES ('ORD000005','CUST00001','CANCELLED','2025-12-30 00:00Z','2026-01-02 01:00Z')
        """)
        conn.exec_driver_sql("""
            INSERT INTO public.payments
                (payment_id,order_id,amount,payment_method,payment_status,created_at,updated_at)
            VALUES ('PAY00000501','ORD000005',6.14,'CARD','FAILED',
                    '2025-12-31 00:00Z','2025-12-31 00:00Z')
        """)
    with pytest.raises(CheckFailed, match="Population drift"):
        run("short", 24)
    with transaction(raw) as db:
        assert latest(db)["run_id"] == "base"
    recovered = run("wider", 72)
    assert recovered["datasets"]["orders"]["updated"] == 1
    assert recovered["datasets"]["orders"]["new"] == 1
    assert recovered["datasets"]["payments"]["new"] == 1
    assert verify_history(raw) == recovered
    print("PASS | 24h attempt rolled back both cursors, 72h retry recovered the order and payment changes")
