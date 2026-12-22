"""Offline policy tests. No Docker, production credentials or database writes."""

import importlib.util
import json
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

import source_accounts as access


def script(name, location):
    file = Path(__file__).resolve().parents[1] / "scripts" / location
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


admin = script("account_migration", "admin/001_source_accounts.py")
verify = script("access_checks", "verification/22_verify_source_access.py")


def grants(purpose):
    privileges = "SELECT" if purpose == "ingest" else "SELECT, INSERT"
    user = f"`oc_crm_{purpose}`@`%`"
    return [f"GRANT USAGE ON *.* TO {user}"] + [
        f"GRANT {privileges} ON `omnicommerce_crm`.`{t}` TO {user}"
        for t in access.TABLES["crm"]
    ]


class TestSourceAccounts(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "accounts"
        self.enterContext(patch.object(access, "ACCOUNT_DIR", self.directory))

    def test_unknown_source_rejected(self):
        with self.assertRaises(ValueError):
            access.login_name("production", "ingest")

    def test_admin_fallback_rejected(self):
        with self.assertRaises(ValueError):
            access.login_name("crm", "root")

    def test_no_development_password_fallback(self):
        with self.assertRaises(FileNotFoundError):
            access.get_config("ecommerce", "ingest")

    def test_private_credentials_and_repr(self):
        password = admin.prepare_secret("crm", "ingest")
        cfg = access.get_config("crm", "ingest")
        self.assertNotIn(password, repr(cfg))
        self.assertEqual(cfg.port, 3307)
        path = access.secret_path("crm", "ingest")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)

    def test_separate_passwords_and_retries(self):
        current = admin.prepare_secret("ecommerce", "ingest")
        self.assertEqual(current, admin.prepare_secret("ecommerce", "ingest"))
        self.assertNotEqual(current, admin.prepare_secret("ecommerce", "app"))

    def test_public_file_rejected(self):
        admin.prepare_secret("crm", "app")
        access.secret_path("crm", "app").chmod(0o644)
        with self.assertRaises(PermissionError):
            access.get_config("crm", "app")

    def test_mixed_username_rejected(self):
        admin.prepare_secret("crm", "ingest")
        path = access.secret_path("crm", "ingest")
        path.write_text(json.dumps({"username": "crm_user", "password": "test"}))
        with self.assertRaises(ValueError):
            access.get_config("crm", "ingest")

    def test_unexpected_identity_rejected(self):
        conn = MagicMock()
        conn.exec_driver_sql.return_value.one.return_value = ("omnicommerce_crm", "root@localhost")
        cfg = SimpleNamespace(database="omnicommerce_crm", username="oc_crm_ingest")
        with self.assertRaises(RuntimeError):
            access.check_identity(conn, "crm", cfg)

    def test_wrong_port_rejected(self):
        with patch.object(admin, "compose", return_value="127.0.0.1:3308"):
            with self.assertRaises(RuntimeError):
                admin.check_endpoint("crm_db", 3306, 3307)

    def test_exact_mysql_read_access(self):
        self.assertTrue(verify.mysql_grants_ok(grants("ingest"), "ingest"))

    def test_exact_mysql_application_access(self):
        self.assertTrue(verify.mysql_grants_ok(grants("app"), "app"))

    def test_missing_mysql_grant_rejected(self):
        self.assertFalse(verify.mysql_grants_ok(grants("ingest")[:-1], "ingest"))

    def test_extra_mysql_write_rejected(self):
        lines = grants("ingest")
        lines[1] = lines[1].replace("SELECT", "SELECT, UPDATE")
        self.assertFalse(verify.mysql_grants_ok(lines, "ingest"))

    def test_postgres_extra_write_rejected(self):
        role = MagicMock()
        role.scalar_one.return_value = True
        rows = [(t, True, False, False, t == "payments") for t in access.TABLES["ecommerce"]]
        self.assertFalse(verify.postgres_grants_ok(MagicMock(side_effect=[role, rows]), "ingest"))

    def test_postgres_elevated_role_rejected(self):
        query = MagicMock()
        query.return_value.scalar_one.return_value = False
        self.assertFalse(verify.postgres_grants_ok(query, "app"))

    def test_session_uses_read_only_and_disposes(self):
        admin.prepare_secret("ecommerce", "ingest")
        engine = MagicMock()
        sql = engine.begin.return_value.__enter__.return_value.exec_driver_sql
        sql.return_value.one.return_value = ("omnicommerce_ecommerce", "oc_ecommerce_ingest")
        factory = SimpleNamespace(create_database_engine=MagicMock(return_value=engine))
        with patch.dict(sys.modules, {"database": factory}):
            with access.source_session("ecommerce"):
                pass
        self.assertIn("READ ONLY", sql.call_args_list[0].args[0])
        engine.dispose.assert_called_once()

    def test_colliding_role_stops_preflight(self):
        pg = MagicMock()
        pg.execute.return_value.fetchone.return_value = (
            "omnicommerce_ecommerce", "ecommerce_user", "on", 4)
        with patch.object(admin, "check_endpoint"), patch.object(
            admin, "mysql", side_effect=["omnicommerce_crm root 2", "%"]
        ):
            with self.assertRaisesRegex(RuntimeError, "Existing role"):
                admin.preflight(pg)
        self.assertFalse(self.directory.exists())
