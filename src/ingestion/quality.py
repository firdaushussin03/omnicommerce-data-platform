"""Reuse the two existing GX suites on decoded raw files."""

from itertools import batched

from .records import CheckFailed, decode


def validate_raw(path, table, report_dir):
    import pandas as pd
    from validation.expectations.order_items import order_item_expectations
    from validation.expectations.payments import payment_expectations
    from validation.runner import validate_dataframe

    build = {"payments": payment_expectations, "order_items": order_item_expectations}[table]
    reports = []
    with path.open("rb") as stream:
        for chunk in batched(stream, 50_000):
            frame = pd.DataFrame.from_records(
                [decode(table, line) for line in chunk], coerce_float=False,
            )
            result, docs = validate_dataframe(
                frame, dataset=f"raw_{table}", expectations=build(), output_dir=report_dir,
            )
            if not result.success:
                raise CheckFailed(f"GX failure on {table}")
            reports.append({
                "rows": len(frame),
                "passed": int(result.statistics["successful_expectations"]),
                "docs": docs.relative_to(report_dir).as_posix(),
            })
    return reports
