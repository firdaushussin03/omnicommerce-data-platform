"""Guard checks happen before opening a database transaction."""

from unittest import TestCase
from unittest.mock import MagicMock

from load_payments import load_payments


class TestPaymentLoaderGuards(TestCase):
    def setUp(self):
        self.engine = MagicMock()
        self.engine.dialect.name = "postgresql"
        self.engine.url.host = "127.0.0.1"
        self.engine.url.port = 5440
        self.engine.url.database = "omnicommerce_ecommerce_test"
        self.engine.url.username = "ecommerce_test_user"

    def tearDown(self):
        self.engine.execution_options.assert_not_called()
        self.engine.begin.assert_not_called()

    def test_wrong_dialect(self):
        self.engine.dialect.name = "mysql"
        with self.assertRaisesRegex(ValueError, "PostgreSQL"):
            load_payments(self.engine, [], [], target="test")

    def test_target_must_be_explicit(self):
        with self.assertRaises(TypeError):
            load_payments(self.engine, [], [])

    def test_unknown_target(self):
        with self.assertRaisesRegex(ValueError, "Unknown"):
            load_payments(self.engine, [], [], target="production")

    def test_wrong_environment(self):
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            load_payments(self.engine, [], [], target="development")

    def test_mixed_target(self):
        self.engine.url.port = 5439
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            load_payments(self.engine, [], [], target="test")

    def test_invalid_batch_sizes(self):
        for size in (True, False, 0, -5, 1.5, "1000", None):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, "batch_size"):
                load_payments(self.engine, [], [], batch_size=size, target="test")

    def test_empty_source(self):
        with self.assertRaisesRegex(ValueError, "No orders"):
            load_payments(self.engine, [], [], target="test")
