import argparse
import sys

from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter

import great_expectations as gx
import pandas as pd

from great_expectations.checkpoint import UpdateDataDocsAction

from extract_payment_references import extract_payment_references
from generate_payments import generate_payments
from reconciliation.extractors import extract_order_items_for_quality
from ingestion.records import FIELDS
from reconciliation.seed_sources import BASELINES, read_stored
from source_access import development_engine
from validate_payments import PAYMENT_COLUMNS
from validation.expectations.order_items import ORDER_ITEM_COLUMNS
from validation.expectations.source_tables import source_expectations


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "outputs" / "gx_validation"


def has_metric_error(info) -> bool:
    """Detect execution errors reported inside GX results."""
    if not isinstance(info, dict):
        return False

    if info.get("raised_exception"):
        return True

    return any(
        has_metric_error(value)
        for value in info.values()
        if isinstance(value, dict)
    )


def validate_dataframe(
    frame: pd.DataFrame,
    *,
    dataset: str,
    expectations: list,
    output_dir: Path,
):
    """Validate a DataFrame and generate native GX Data Docs."""
    output_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(mkdtemp(prefix=f"{dataset}-", dir=output_dir))

    context = gx.get_context(
        mode="file",
        project_root_dir=str(run_dir),
    )
    source = context.data_sources.add_pandas(name="omnicommerce_pandas")
    asset = source.add_dataframe_asset(name=dataset)
    batch = asset.add_batch_definition_whole_dataframe(name=f"{dataset}_batch")

    suite = context.suites.add(
        gx.ExpectationSuite(name=f"{dataset}_quality")
    )
    for expectation in expectations:
        suite.add_expectation(expectation)
    suite.save()

    definition = context.validation_definitions.add(
        gx.ValidationDefinition(
            name=f"validate_{dataset}",
            data=batch,
            suite=suite,
        )
    )
    checkpoint = context.checkpoints.add(
        gx.Checkpoint(
            name=f"{dataset}_checkpoint",
            validation_definitions=[definition],
            actions=[
                UpdateDataDocsAction(
                    name="update_data_docs",
                    site_names=["local_site"],
                )
            ],
            result_format={
                "result_format": "SUMMARY",
                "partial_unexpected_count": 5,
            },
        )
    )
    checkpoint_result = checkpoint.run(batch_parameters={"dataframe": frame})
    result, = checkpoint_result.run_results.values()

    docs_path = (
        Path(context.root_directory)
        / "uncommitted"
        / "data_docs"
        / "local_site"
        / "index.html"
    )
    if not docs_path.is_file():
        raise RuntimeError("GX Data Docs were not generated.")
    if any(has_metric_error(check.exception_info) for check in result.results):
        raise RuntimeError("GX metric execution failed.")
    if result.statistics["evaluated_expectations"] != len(expectations):
        raise RuntimeError("Unexpected expectation count.")
    return result, docs_path


def extract_payments_for_quality(engine) -> list[dict]:
    """Read stored attempts exactly as PostgreSQL returns them, including bad rows."""
    if engine.dialect.name != "postgresql":
        raise ValueError("Stored payment validation requires PostgreSQL.")

    with engine.begin() as connection:
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        connection.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
        result = connection.exec_driver_sql("""
            SELECT payment_id, order_id, amount, payment_method,
                   payment_status, created_at, updated_at
            FROM public.payments
            ORDER BY payment_id
        """)
        return [dict(row) for row in result.mappings()]


def _validation_input(engine, dataset, source):
    """Keep each source distinct in the Data Docs and the run directory."""
    if dataset in BASELINES and source == "stored":
        records = read_stored(dataset)
        columns = FIELDS[dataset]
        name = f"{dataset}_stored"
    elif dataset == "order_items" and source == "stored":
        records = extract_order_items_for_quality(engine)
        columns = ORDER_ITEM_COLUMNS
        name = "order_items"
    elif dataset == "payments" and source in ("stored", "generated"):
        if source == "generated":
            references = extract_payment_references(engine)
            records = generate_payments(references, seed=42)
        else:
            records = extract_payments_for_quality(engine)
        columns = PAYMENT_COLUMNS
        name = f"payments_{source}"
    else:
        raise ValueError("Unsupported dataset and source combination.")

    # Do not hide extra fields in nonempty data or turn Decimal amounts into floats.
    frame = (
        pd.DataFrame.from_records(records, coerce_float=False)
        if len(records)
        else pd.DataFrame(columns=columns)
    )
    return frame, source_expectations(dataset), name


def main(argv=None) -> int:
    """Run development data quality validation."""
    parser = argparse.ArgumentParser(
        description="Run OmniCommerce data quality validation."
    )
    parser.add_argument("--dataset", required=True, choices=sorted(FIELDS))
    parser.add_argument(
        "--source",
        choices=["stored", "generated"],
        default="stored",
        help="Read stored rows by default. Generated payments use seed 42 in memory.",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)
    if args.source == "generated" and args.dataset != "payments":
        parser.error("--source generated requires --dataset payments")

    start = perf_counter()
    try:
        if args.dataset in BASELINES:
            frame, expectations, name = _validation_input(None, args.dataset, args.source)
        else:
            with development_engine() as engine:
                frame, expectations, name = _validation_input(engine, args.dataset, args.source)

        result, docs_path = validate_dataframe(
            frame,
            dataset=name,
            expectations=expectations,
            output_dir=args.output_dir,
        )
    except Exception as error:
        print(f"ERROR: {type(error).__name__}", file=sys.stderr)
        return 2

    print("\nData quality validation")
    print(f"Dataset: {args.dataset}")
    print(f"Source: {args.source}")
    if args.source == "generated":
        print("Seed: 42")
    print(f"Records: {len(frame):,}")
    print(f"Status: {'PASS' if result.success else 'FAIL'}")
    for name, value in result.statistics.items():
        print(f"{name}: {value}")

    print("\nIndividual expectations")
    for check in result.results:
        print(
            "PASS" if check.success else "FAIL",
            check.expectation_config.type,
            check.expectation_config.kwargs.get("column", "table"),
        )

    print(f"\nData Docs: {docs_path}")
    print(f"Duration: {perf_counter() - start:.4f} seconds")
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
