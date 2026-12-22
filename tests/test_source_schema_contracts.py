"""Negative fixtures mutate only in-memory copies of the reviewed contract."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock

import yaml

from validation import schema_catalogs as catalog
from validation.schema_contracts import SECTIONS, compare_schema, load_contract


class TestSchemaContract(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = load_contract()

    def setUp(self):
        self.expected = self.contract["ecommerce"]
        self.actual = deepcopy(self.expected)

    def issues(self):
        return compare_schema(self.expected, self.actual)

    def change(self, table, section, name, value):
        self.actual[table][section][name] = value
        issues = self.issues()
        self.assertEqual(len(issues), 1)
        self.assertIn(f"{table}.{section}.{name}", issues[0])

    def test_reviewed_inventory(self):
        for source, counts in [("crm", [9, 9, 4]), ("ecommerce", [24, 19, 12])]:
            tables = self.contract[source].values()
            self.assertEqual([sum(len(t[s]) for t in tables) for s in SECTIONS], counts)

    def test_column_order_independent(self):
        columns = self.actual["payments"]["columns"]
        columns["payment_id"] = columns.pop("payment_id")
        self.assertEqual(self.issues(), [])

    def test_missing_table(self):
        del self.actual["orders"]
        self.assertEqual(self.issues(), ["orders missing or inaccessible"])

    def test_view_cannot_replace_table(self):
        self.actual["payments"]["kind"] = "v"
        self.assertIn("payments expected ordinary table", self.issues()[0])

    def test_renamed_column(self):
        columns = self.actual["payments"]["columns"]
        columns["value"] = columns.pop("amount")
        self.assertEqual(self.issues(), [
            "payments.columns.amount missing",
            "payments.columns.value unexpected",
        ])

    def test_money_precision(self):
        self.change("payments", "columns", "amount", "numeric(10,2) NOT NULL")

    def test_money_scale(self):
        self.change("order_items", "columns", "unit_price", "numeric(12,4) NOT NULL")

    def test_nullable_quantity(self):
        self.change("order_items", "columns", "quantity", "integer NULL")

    def test_default_removed(self):
        self.change("orders", "columns", "updated_at", "timestamp with time zone NOT NULL")

    def test_varchar_length(self):
        self.change("products", "columns", "sku", "character varying(30) NOT NULL")

    def test_wrong_primary_key(self):
        self.change("payments", "constraints", "payments_pkey", "PRIMARY KEY (order_id)")

    def test_missing_foreign_key(self):
        del self.actual["payments"]["constraints"]["fk_payments_order"]
        self.assertEqual(self.issues(), ["payments.constraints.fk_payments_order missing"])

    def test_changed_delete_rule(self):
        name = "fk_order_items_order"
        value = self.expected["order_items"]["constraints"][name]
        self.change("order_items", "constraints", name, value.replace("RESTRICT", "CASCADE"))

    def test_same_name_weaker_check(self):
        self.change("payments", "constraints", "chk_payment_amount",
                    "CHECK ((amount >= (0)::numeric))")

    def test_pair_uniqueness_missing(self):
        del self.actual["order_items"]["constraints"]["uq_order_items_order_product"]
        self.assertEqual(len(self.issues()), 1)

    def test_index_key_order(self):
        name = "idx_orders_updated_id"
        value = self.expected["orders"]["indexes"][name]
        self.change("orders", "indexes", name,
                    value.replace("updated_at, order_id", "order_id, updated_at"))

    def test_partial_index_predicate(self):
        name = "idx_payments_pending_created"
        value = self.expected["payments"]["indexes"][name]
        self.change("payments", "indexes", name, value.replace("PENDING", "PAID"))

    def test_bad_config_does_not_pass(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "bad.yaml"
            data = deepcopy(self.contract)
            del data["crm"]["customers"]
            path.write_text(yaml.safe_dump(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_contract(path)

    def test_duplicate_yaml_key(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.yaml"
            path.write_text("version: 1\n" + yaml.safe_dump(self.contract), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                load_contract(path)


class TestCatalogs(TestCase):
    def test_mysql_literal_rendering(self):
        for prefix in ("_utf8mb4", "_latin1", ""):
            clause = f"(trim(`city`) <> {prefix}'')"
            self.assertEqual(catalog.mysql_check(clause), "CHECK (trim(city) <> '')")
        self.assertNotEqual(catalog.mysql_check("(trim(city) <> 'X')"),
                            "CHECK (trim(city) <> '')")

    def test_disabled_check_and_invisible_index(self):
        rows = {
            catalog.MYSQL_TABLES: [("customers", "BASE TABLE", "InnoDB")],
            catalog.MYSQL_COLUMNS: [],
            catalog.MYSQL_CONSTRAINTS: [
                ("customers", "rule", "CHECK", "NO", None, None, None,
                 None, None, None, "(trim(full_name) <> '')"),
            ],
            catalog.MYSQL_INDEXES: [
                ("customers", "email", "email", 0, "BTREE", "NO", None, "A"),
            ],
        }
        table = catalog.mysql_catalog(rows.__getitem__, "crm")["customers"]
        self.assertIn("NOT ENFORCED", table["constraints"]["rule"])
        self.assertIn("INVISIBLE", table["indexes"]["email"])

    def test_unvalidated_constraint_and_invalid_index(self):
        rows = {
            catalog.PG_TABLES: [("payments", "r")],
            catalog.PG_COLUMNS: [],
            catalog.PG_CONSTRAINTS: [("payments", "rule", False, "CHECK (true)")],
            catalog.PG_INDEXES: [("payments", "idx", False, True, "index definition")],
        }
        table = catalog.postgres_catalog(rows.__getitem__)["payments"]
        self.assertIn("unvalidated", table["constraints"]["rule"])
        self.assertIn("valid=False", table["indexes"]["idx"])

    def test_wrong_dialect_rejected_before_connection(self):
        engine = MagicMock()
        engine.dialect.name = "postgresql"
        with self.assertRaises(ValueError):
            catalog.inspect_source(engine, "crm")
        engine.connect.assert_not_called()

    def test_database_failure_propagates(self):
        engine = MagicMock()
        engine.dialect.name = "mysql"
        query = engine.connect.return_value.__enter__.return_value.exec_driver_sql
        query.side_effect = RuntimeError("Unavailable")
        with self.assertRaisesRegex(RuntimeError, "Unavailable"):
            catalog.inspect_source(engine, "crm")

    def test_read_only_before_catalog_queries(self):
        for source, dialect in (("crm", "mysql"), ("ecommerce", "postgresql")):
            engine = MagicMock()
            engine.dialect.name = dialect
            engine.url.database = "sandbox"
            query = engine.connect.return_value.__enter__.return_value.exec_driver_sql
            query.return_value.scalar_one.return_value = "sandbox"
            self.assertEqual(catalog.inspect_source(engine, source), {})
            sql = [call.args[0] for call in query.call_args_list]
            self.assertIn("READ ONLY", " ".join(sql[:2]))
            self.assertTrue(all(s.strip().startswith("SELECT") for s in sql[-4:]))
