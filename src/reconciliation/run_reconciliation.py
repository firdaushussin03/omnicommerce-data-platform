import argparse
import sys

from source_access import development_engine

from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from reconciliation.configuration import DATASETS, load_dataset_config
from reconciliation.seed_sources import BASELINES
from reconciliation.engine import run_reconciliation
from reconciliation.reporting import (
    print_summary,
    write_report,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]

CONFIG_DIR = Path(__file__).resolve().parent / "config"

DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT / "outputs" / "reconciliation"
)


DATASET_CONFIGS = {name: CONFIG_DIR / f"{name}.yaml" for name in DATASETS}


EXIT_CODES = {
    "PASS": 0,
    "FAIL": 1,
    "ERROR": 2,
}


def main(argv=None) -> int:
    """Execute a configured reconciliation workflow."""

    parser = argparse.ArgumentParser(
        description="Run OmniCommerce dataset reconciliation."
    )

    parser.add_argument(
        "--dataset",
        required=True,
        choices=sorted(DATASET_CONFIGS),
        help="Dataset to reconcile.",
    )

    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for reconciliation reports.",
    )

    args = parser.parse_args(argv)

    start = perf_counter()

    report = {
        "run_id": uuid4().hex,
        "dataset": args.dataset,
        "boundary": "generated_records_to_source_database",
        "snapshot_scope": "initial_seed_snapshot",
        "seed": 42,
        "tool": "SQLAlchemy + SQL + Pandas",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "ERROR",
        "checks": {},
        "not_run": [],
    }

    config = None

    try:
        config = load_dataset_config(
            DATASET_CONFIGS[args.dataset]
        )

        if config["dataset"] != args.dataset:
            raise ValueError(
                "Selected dataset does not match configuration."
            )

        if args.dataset in BASELINES:
            result = run_reconciliation(None, config)
        else:
            with development_engine() as engine:
                result = run_reconciliation(engine, config)

        if result["status"] not in {"PASS", "FAIL"}:
            raise RuntimeError(
                "Unexpected reconciliation result."
            )

        report.update({
            "status": result["status"],
            "checks": result["checks"],
            "not_run": result["not_run"],
        })

    except Exception as error:
        report["status"] = "ERROR"

        # Avoid persisting potentially sensitive exception details.
        report["error"] = type(error).__name__

        if config is not None:
            report["not_run"] = (
                config["checks"]
                + config["business_rules"]
            )

    report["duration_seconds"] = round(
        perf_counter() - start,
        4,
    )

    try:
        report_path = write_report(
            report,
            args.output_dir,
        )

    except (OSError, ValueError, TypeError) as error:
        print(
            f"ERROR: Unable to write reconciliation report "
            f"({type(error).__name__}).",
            file=sys.stderr,
        )

        return EXIT_CODES["ERROR"]

    print_summary(report, report_path)

    return EXIT_CODES[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
