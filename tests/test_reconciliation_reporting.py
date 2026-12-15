import json

from decimal import Decimal

import pytest

from reconciliation.reporting import (
    print_summary,
    write_report,
)


def test_exact_decimal_report(tmp_path):
    report = {
        "run_id": "test-run",
        "status": "PASS",
        "amount": Decimal("43510455.90"),
    }

    path = write_report(report, tmp_path)

    stored = json.loads(
        path.read_text(encoding="utf-8")
    )

    assert stored["amount"] == "43510455.90"

    assert Decimal(stored["amount"]) == report["amount"]

    assert path.name == "test-run.json"


def test_report_cannot_be_overwritten(tmp_path):
    report = {
        "run_id": "test-run",
        "status": "PASS",
    }

    path = write_report(report, tmp_path)

    changed = {
        **report,
        "status": "FAIL",
    }

    with pytest.raises(FileExistsError):
        write_report(changed, tmp_path)

    stored = json.loads(
        path.read_text(encoding="utf-8")
    )

    assert stored["status"] == "PASS"


def test_unsupported_report_value(tmp_path):
    report = {
        "run_id": "test-run",
        "value": object(),
    }

    with pytest.raises(
        TypeError,
        match="Unsupported report value",
    ):
        write_report(report, tmp_path)

    assert list(tmp_path.iterdir()) == []


def test_terminal_summary(tmp_path, capsys):
    report = {
        "run_id": "test-run",
        "dataset": "order_items",
        "started_at": "2026-12-01T00:00:00+00:00",
        "status": "FAIL",
        "checks": {
            "monetary_total": {
                "status": "FAIL",
                "details": {
                    "expected": Decimal("80.20"),
                    "actual": Decimal("80.21"),
                },
            },
        },
        "not_run": ["stored_order_item_validation"],
        "duration_seconds": 0.5,
    }

    path = write_report(report, tmp_path)

    print_summary(report, path)

    output = capsys.readouterr().out

    assert "Status: FAIL" in output
    assert "monetary_total" in output
    assert "80.20" in output
    assert "80.21" in output
    assert "stored_order_item_validation" in output
    assert str(path) in output