"""Reuse source GX suites on decoded raw files."""

from itertools import batched

from .records import CheckFailed, decode


# Keep offline replay independent of GX imports. Historical evidence stays readable.
SUITE_SIZES = {
    "customers": 9, "customer_addresses": 9, "products": 12, "orders": 9,
    "order_items": 10, "payments": 15,
}


def check_evidence(table, info, version):
    """Verify exact suite coverage, including zero-row incremental windows."""
    if type(version) is not int or version not in (1, 2):
        raise CheckFailed("Unsupported evidence version")
    if version == 1 and table not in ("payments", "order_items"):
        return
    reports = info.get("gx")
    if (not isinstance(reports, list)
            or any(not isinstance(r, dict) or type(r.get("rows")) is not int
                   or r["rows"] <= 0 or r.get("passed") != SUITE_SIZES[table]
                   for r in reports)
            or sum(r["rows"] for r in reports) != info["compared"]):
        raise CheckFailed(f"Incomplete GX evidence for {table}")


def validate_raw(path, table, report_dir):
    import pandas as pd
    from validation.expectations.source_tables import source_expectations
    from validation.runner import validate_dataframe

    reports = []
    with path.open("rb") as stream:
        for chunk in batched(stream, 50_000):
            frame = pd.DataFrame.from_records(
                [decode(table, line) for line in chunk], coerce_float=False,
            )
            result, docs = validate_dataframe(
                frame, dataset=f"raw_{table}", expectations=source_expectations(table), output_dir=report_dir,
            )
            if not result.success:
                raise CheckFailed(f"GX failure on {table}")
            reports.append({
                "rows": len(frame),
                "passed": int(result.statistics["successful_expectations"]),
                "docs": docs.relative_to(report_dir).as_posix(),
            })
    return reports
