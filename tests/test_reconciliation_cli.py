import json

import source_access

from contextlib import contextmanager
from types import SimpleNamespace

import pytest

import reconciliation.run_reconciliation as cli


@pytest.fixture
def fake_engine(monkeypatch):

    @contextmanager
    def open_engine():
        yield object()

    monkeypatch.setattr(
        cli,
        "development_engine",
        open_engine,
    )


def execute(output_dir):
    return cli.main([
        "--dataset",
        "order_items",
        "--output-dir",
        str(output_dir),
    ])


def read_report(directory):
    files = list(directory.glob("*.json"))

    assert len(files) == 1

    return json.loads(
        files[0].read_text(encoding="utf-8")
    )


@pytest.mark.parametrize(
    "status,expected_exit_code",
    [
        ("PASS", 0),
        ("FAIL", 1),
    ],
)
def test_reconciliation_exit_codes(
    tmp_path,
    monkeypatch,
    fake_engine,
    status,
    expected_exit_code,
):
    def fake_reconciliation(engine, config):
        return {
            "dataset": config["dataset"],
            "status": status,
            "checks": {
                "row_count": {
                    "status": status,
                    "details": {},
                },
            },
            "not_run": [],
        }

    monkeypatch.setattr(
        cli,
        "run_reconciliation",
        fake_reconciliation,
    )

    exit_code = execute(tmp_path)

    report = read_report(tmp_path)

    assert exit_code == expected_exit_code
    assert report["status"] == status
    assert report["dataset"] == "order_items"
    assert report["duration_seconds"] >= 0

    assert len(report["run_id"]) == 32


def test_extraction_error_report(
    tmp_path,
    monkeypatch,
    fake_engine,
):
    def failed_reconciliation(engine, config):
        raise ConnectionError(
            "Potentially sensitive connection details."
        )

    monkeypatch.setattr(
        cli,
        "run_reconciliation",
        failed_reconciliation,
    )

    assert execute(tmp_path) == 2

    report = read_report(tmp_path)

    assert report["status"] == "ERROR"
    assert report["error"] == "ConnectionError"
    assert report["checks"] == {}
    assert len(report["not_run"]) == 9

    assert "sensitive" not in str(report)


def test_configuration_error_report(
    tmp_path,
    monkeypatch,
):
    def invalid_configuration(path):
        raise ValueError("Invalid configuration.")

    monkeypatch.setattr(
        cli,
        "load_dataset_config",
        invalid_configuration,
    )

    assert execute(tmp_path) == 2

    report = read_report(tmp_path)

    assert report["status"] == "ERROR"
    assert report["error"] == "ValueError"


def test_report_write_failure(
    tmp_path,
    monkeypatch,
    fake_engine,
    capsys,
):
    def successful_reconciliation(engine, config):
        return {
            "dataset": config["dataset"],
            "status": "PASS",
            "checks": {},
            "not_run": [],
        }

    monkeypatch.setattr(
        cli,
        "run_reconciliation",
        successful_reconciliation,
    )

    invalid_directory = tmp_path / "existing_file"

    invalid_directory.write_text(
        "not a directory",
        encoding="utf-8",
    )

    assert execute(invalid_directory) == 2

    output = capsys.readouterr()

    assert "Unable to write reconciliation report" in output.err

    assert "Status: PASS" not in output.out


def test_unsafe_database_target(monkeypatch):
    monkeypatch.setattr(
        source_access,
        "load_dotenv",
        lambda *args, **kwargs: None,
    )

    monkeypatch.setattr(
        source_access,
        "load_ecommerce_config",
        lambda: SimpleNamespace(
            host="127.0.0.1",
            port=5439,
            database="unexpected_database",
            username="ecommerce_user",
        ),
    )

    with pytest.raises(
        RuntimeError,
        match="Unsafe development reconciliation target",
    ):
        with cli.development_engine():
            pytest.fail("Unsafe database target was accepted.")