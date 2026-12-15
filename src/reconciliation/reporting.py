import json

from decimal import Decimal
from numbers import Integral
from pathlib import Path


def json_default(value):
    """Serialize supported values without losing monetary precision."""

    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite Decimal in report.")

        return str(value)

    if isinstance(value, Integral):
        return int(value)

    raise TypeError(
        f"Unsupported report value: {type(value).__name__}"
    )


def write_report(
    report: dict,
    output_dir: str | Path,
) -> Path:
    """Persist one reconciliation report per execution."""

    content = json.dumps(
        report,
        indent=2,
        default=json_default,
        allow_nan=False,
    )

    directory = Path(output_dir)

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    path = directory / f"{report['run_id']}.json"

    with path.open("x", encoding="utf-8") as file:
        file.write(content + "\n")

    return path


def print_summary(
    report: dict,
    report_path: Path,
) -> None:
    """Display reconciliation results in the terminal."""

    print("\nReconciliation run")
    print(f"Run ID: {report['run_id']}")
    print(f"Dataset: {report['dataset']}")
    print(f"Started at: {report['started_at']}")
    print(f"Status: {report['status']}")

    print("\nCheck results")

    for name, result in report["checks"].items():
        print(f"{result['status']:5} | {name}")

        if result["details"]:
            details = json.dumps(
                result["details"],
                default=json_default,
                allow_nan=False,
            )

            print(f"        {details}")

    if report["not_run"]:
        print("\nChecks not executed:")

        for name in report["not_run"]:
            print(f"  - {name}")

    if "error" in report:
        print(f"\nExecution error: {report['error']}")

    print(
        f"\nDuration: "
        f"{report['duration_seconds']:.4f} seconds"
    )

    print(f"Report: {report_path}")