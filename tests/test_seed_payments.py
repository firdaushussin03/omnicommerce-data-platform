"""Orchestration guards and payment stage wiring without database access."""

from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

import seed_ecommerce as workflow
import seed_payments as stage


class TestPaymentStage(TestCase):
    def test_flag_must_be_boolean(self):
        with patch.object(workflow, "load_dotenv") as configure:
            for flag in (1, "true", None):
                with self.subTest(flag=flag), self.assertRaisesRegex(TypeError, "boolean"):
                    workflow.seed_ecommerce(10, 25, target="test", order_count=10,
                                            include_order_items=True, include_payments=flag)
            configure.assert_not_called()

    def test_payments_require_items_before_configuration(self):
        with patch.object(workflow, "load_dotenv") as configure:
            with self.assertRaisesRegex(ValueError, "requires order item"):
                workflow.seed_ecommerce(10, 25, target="test", order_count=10,
                                        include_payments=True)
            configure.assert_not_called()

    def test_payments_and_items_require_orders(self):
        with patch.object(workflow, "load_dotenv") as configure:
            with self.assertRaisesRegex(ValueError, "requires an order count"):
                workflow.seed_ecommerce(10, 25, target="test", include_order_items=True,
                                        include_payments=True)
            configure.assert_not_called()

    def test_same_count_wrong_order_stops_before_generation(self):
        with (
            patch.object(stage, "extract_payment_references",
                         return_value=[{"order_id": "ORD000002"}]),
            patch.object(stage, "generate_payments") as generate,
            patch.object(stage, "load_payments") as load,
        ):
            with self.assertRaisesRegex(ValueError, "requested order IDs"):
                stage.seed_payments(object(), expected_order_ids={"ORD000001"},
                                    seed=42, batch_size=7, target="test")
            generate.assert_not_called()
            load.assert_not_called()

    def test_stage_forwards_inputs_and_readback(self):
        engine = object()
        refs = [{"order_id": "ORD000007"}]
        attempts = [{"payment_id": "PAY00000701"}, {"payment_id": "PAY00000702"}]
        totals = {"inserted": 1, "skipped": 1, "total": 2, "net_paid": Decimal("6.14")}
        with (
            patch.object(stage, "extract_payment_references", return_value=refs) as extract,
            patch.object(stage, "generate_payments", return_value=attempts) as generate,
            patch.object(stage, "load_payments", return_value=totals) as load,
            patch.object(stage, "perf_counter", side_effect=[0, 1, 3, 6]),
        ):
            result = stage.seed_payments(engine, expected_order_ids={"ORD000007"},
                                         seed=17, batch_size=7, target="test")
        extract.assert_called_once_with(engine)
        generate.assert_called_once_with(refs, seed=17)
        load.assert_called_once_with(engine=engine, payments=attempts, references=refs,
                                     batch_size=7, target="test")
        self.assertEqual(result, {
            **totals, "orders": 1, "generated": 2,
            "extraction_seconds": 1, "generation_seconds": 2, "loading_seconds": 3,
        })
