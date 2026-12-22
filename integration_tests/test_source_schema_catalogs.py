"""Use the project's existing isolated test fixtures. No changes to schema."""

from validation.schema_catalogs import inspect_source
from validation.schema_contracts import compare_schema, load_contract


def check_test_schema(engine, source, database):
    assert engine.url.database == database
    actual = inspect_source(engine, source)
    issues = compare_schema(load_contract()[source], actual)
    assert not issues, "\n".join(issues)


def test_crm_schema(clean_engine):
    check_test_schema(clean_engine, "crm", "omnicommerce_crm_test")


def test_ecommerce_schema(clean_postgres_engine):
    check_test_schema(clean_postgres_engine, "ecommerce", "omnicommerce_ecommerce_test")
