"""Use both isolated Compose fixtures and the actual GX runner."""

from contextlib import contextmanager
import json

import pytest

from ingestion.records import CheckFailed
from ingestion.snapshot import manifest_path, run_full, verify_run


def guard(engine, source):
    mysql = source == "crm"
    expected = (
        ("127.0.0.1", 3308, "omnicommerce_crm_test", "crm_test_user") if mysql else
        ("127.0.0.1", 5440, "omnicommerce_ecommerce_test", "ecommerce_test_user")
    )
    url = engine.url
    if (url.host, url.port, url.database, url.username) != expected:
        pytest.fail("Refusing unexpected test endpoint")
    with engine.connect() as conn:
        sql = ("SELECT DATABASE(), SUBSTRING_INDEX(CURRENT_USER(), '@', 1)" if mysql
               else "SELECT current_database(), current_user")
        if tuple(conn.exec_driver_sql(sql).one()) != expected[2:]:
            pytest.fail("Unexpected test database identity")


@pytest.fixture
def test_sessions(clean_engine, clean_postgres_engine):
    engines = {"crm": clean_engine, "ecommerce": clean_postgres_engine}
    for source, engine in engines.items():
        guard(engine, source)

    @contextmanager
    def session(source, purpose):
        assert purpose == "ingest"
        with engines[source].begin() as conn:
            if source == "crm":
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                conn.exec_driver_sql("START TRANSACTION READ ONLY")
                conn.exec_driver_sql("SET SESSION time_zone = '+00:00'")
            else:
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                conn.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
            yield conn

    return engines, session


def test_full_run_with_real_drivers_and_gx(test_sessions, tmp_path):
    engines, session = test_sessions
    with engines["crm"].begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO customers (customer_id, full_name, email, created_at)
            VALUES ('CUST00001','Amina','amina@example.com','2025-01-01 00:00:00'),
                   ('CUST00002','Ali','ali@example.com','2025-01-01 00:00:00')
        """)
        conn.exec_driver_sql("""
            INSERT INTO customer_addresses (address_id, customer_id, city, state, postcode)
            VALUES ('ADR000001','CUST00001','Kangar','Perlis','01000')
        """)
    with engines["ecommerce"].begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO public.products (product_id, sku, product_name, unit_price)
            VALUES ('PROD00001','PEN-00001','Pen',6.14)
        """)
        conn.exec_driver_sql("""
            INSERT INTO public.orders (order_id, customer_id, order_status)
            VALUES ('ORD000007','CUST00001','DELIVERED')
        """)
        conn.exec_driver_sql("""
            INSERT INTO public.order_items (order_item_id, order_id, product_id, quantity, unit_price)
            VALUES ('OIT000001','ORD000007','PROD00001',1,6.14)
        """)
        conn.exec_driver_sql("""
            INSERT INTO public.payments (payment_id, order_id, amount, payment_method, payment_status)
            VALUES ('PAY00000701','ORD000007',6.14,'EWALLET','FAILED'),
                   ('PAY00000702','ORD000007',6.14,'FPX','PAID')
        """)
    raw = tmp_path / "raw"
    manifest = run_full("integration", 1, session=session, raw=raw, reports=tmp_path / "docs")
    assert verify_run("integration", raw) == manifest
    assert manifest["total_rows"] == 8
    assert manifest["version"] == 2
    for name, count in (("customers", 9), ("customer_addresses", 9), ("products", 12), ("orders", 9)):
        assert manifest["datasets"][name]["gx"][0]["passed"] == count
    items = manifest["datasets"]["order_items"]
    payments = manifest["datasets"]["payments"]
    assert items["gx"][0]["passed"] == 10
    assert payments["gx"][0]["passed"] == 15
    assert payments["pages"] == 2
    assert payments["raw_controls"]["attempted_rm"] == "12.28"
    assert payments["raw_controls"]["net_paid_rm"] == "6.14"
    assert json.loads((raw / manifest["datasets"]["customer_addresses"]["file"]).read_text())[
        "postcode"
    ] == "01000"


def test_empty_test_databases_block_publication(test_sessions, tmp_path):
    _, session = test_sessions
    with pytest.raises(CheckFailed):
        run_full("empty", session=session, raw=tmp_path, reports=tmp_path / "docs")
    assert json.loads(manifest_path(tmp_path, "empty").read_text())["status"] == "FAIL"
    assert not (tmp_path / "crm" / "empty").exists()
