import pandas as pd
from decimal import Inexact, localcontext


def compare_records(
    expected: pd.DataFrame,
    actual: pd.DataFrame,
    *,
    key_columns: list[str],
    compare_columns: list[str],
    nullable_columns: tuple[str, ...] = (),
) -> dict:
    """Compare normalized datasets using unique reconciliation keys."""

    columns = [*key_columns, *compare_columns]

    if (
        not key_columns
        or not compare_columns
        or len(set(columns)) != len(columns)
    ):
        raise ValueError("Invalid comparison columns.")

    if any(
        column in {"_merge", "changed_columns"}
        or column.endswith(("_expected", "_actual"))
        for column in columns
    ):
        raise ValueError("Reserved comparison column name.")

    if not set(nullable_columns) <= set(compare_columns):
        raise ValueError("Invalid nullable columns.")

    required = [
        column for column in columns
        if column not in nullable_columns
    ]

    frames = []

    for label, frame in (
        ("expected", expected),
        ("actual", actual),
    ):
        if (
            not frame.columns.is_unique
            or set(frame.columns) != set(columns)
        ):
            raise ValueError(f"{label}: schema mismatch.")

        if frame[required].isna().any().any():
            raise ValueError(f"{label}: null in required column.")

        if frame.duplicated(subset=key_columns).any():
            raise ValueError(f"{label}: duplicate key.")

        frames.append(
            frame[columns].astype({
                column: object for column in compare_columns
            })
        )

    merged = frames[0].merge(
        frames[1],
        on=key_columns,
        how="outer",
        indicator=True,
        validate="one_to_one",
        suffixes=("_expected", "_actual"),
    )

    missing = merged.loc[merged["_merge"] == "left_only"]
    unexpected = merged.loc[merged["_merge"] == "right_only"]
    matched = merged.loc[merged["_merge"] == "both"]

    changes = pd.DataFrame(index=matched.index)

    for column in compare_columns:
        left = matched[f"{column}_expected"]
        right = matched[f"{column}_actual"]

        present = left.notna() & right.notna()
        equal = left.isna() & right.isna()

        equal.loc[present] = left.loc[present].eq(
            right.loc[present]
        )

        changes[column] = ~equal

    modified = matched.loc[changes.any(axis=1)]
    identical = len(matched) - len(modified)

    if (
        len(expected) != identical + len(modified) + len(missing)
        or len(actual) != identical + len(modified) + len(unexpected)
    ):
        raise RuntimeError("Reconciliation counts do not balance.")

    modified_sample = modified[key_columns].head(5).copy()

    modified_sample["changed_columns"] = [
        changes.columns[changes.loc[index]].tolist()
        for index in modified_sample.index
    ]

    return {
        "expected": len(expected),
        "actual": len(actual),
        "identical": identical,
        "modified": len(modified),
        "missing": len(missing),
        "unexpected": len(unexpected),
        "changed_columns": {
            column: int(changes[column].sum())
            for column in compare_columns
        },
        "samples": {
            "missing": missing[key_columns].head(5).to_dict("records"),
            "unexpected": unexpected[key_columns].head(5).to_dict("records"),
            "modified": modified_sample.to_dict("records"),
        },
        "matches": not (
            len(modified) or len(missing) or len(unexpected)
        ),
    }

def group_totals(
    frame: pd.DataFrame,
    *,
    key_columns: list[str],
    sum_columns: list[str],
) -> pd.DataFrame:
    """Calculate grouped counts and sums from normalized records."""

    columns = [*key_columns, *sum_columns]

    if (
        not key_columns
        or not sum_columns
        or len(set(columns)) != len(columns)
        or "row_count" in columns
    ):
        raise ValueError("Invalid aggregate columns.")

    if (
        not frame.columns.is_unique
        or not set(columns) <= set(frame.columns)
    ):
        raise ValueError("Missing or ambiguous aggregate columns.")

    if frame[columns].isna().any().any():
        raise ValueError("Null aggregate input.")

    data = frame[columns].astype({
        column: object for column in sum_columns
    })

    with localcontext() as context:
        context.prec = 40
        context.traps[Inexact] = True

        return (
            data.groupby(key_columns, sort=False)
            .agg(
                row_count=(key_columns[0], "size"),
                **{
                    column: (column, "sum")
                    for column in sum_columns
                },
            )
            .reset_index()
        )