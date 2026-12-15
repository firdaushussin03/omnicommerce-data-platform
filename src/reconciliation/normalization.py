from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from decimal import Decimal

import pandas as pd


SUPPORTED_TYPES = {
    "string",
    "integer",
    "decimal",
    "timestamp",
    "boolean",
}


def normalize_value(value, data_type):
    """Validate a scalar and normalize it without losing precision."""

    if data_type == "string":
        if isinstance(value, str):
            return value

    elif data_type == "integer":
        if type(value) is int:
            return value

    elif data_type == "decimal":
        if isinstance(value, Decimal) and value.is_finite():
            return value

    elif data_type == "timestamp":
        if (
            isinstance(value, datetime)
            and value.utcoffset() is not None
        ):
            return value.astimezone(timezone.utc)

    elif data_type == "boolean":
        if type(value) is bool:
            return value

    raise ValueError(f"Invalid {data_type} value.")


def normalize_records(
    records: Iterable[Mapping],
    *,
    column_types: dict[str, str],
    nullable_columns: tuple[str, ...] = (),
) -> pd.DataFrame:
    """Prepare raw records for exact dataset comparison."""

    if not column_types:
        raise ValueError("Column definitions are required.")

    if not set(column_types.values()) <= SUPPORTED_TYPES:
        raise ValueError("Unsupported column type.")

    if not set(nullable_columns) <= set(column_types):
        raise ValueError("Unknown nullable column.")

    values = {column: [] for column in column_types}

    for position, record in enumerate(records):
        if (
            not isinstance(record, Mapping)
            or set(record) != set(column_types)
        ):
            raise ValueError(f"Row {position}: schema mismatch.")

        for column, data_type in column_types.items():
            value = record[column]

            if value is None or value is pd.NA or value is pd.NaT:
                if column not in nullable_columns:
                    raise ValueError(
                        f"Row {position}, {column}: prohibited null."
                    )

                values[column].append(None)
                continue

            try:
                normalized = normalize_value(value, data_type)
            except ValueError as error:
                raise ValueError(
                    f"Row {position}, {column}: {error}"
                ) from error

            values[column].append(normalized)

    return pd.DataFrame({
        column: pd.Series(data, dtype=object)
        for column, data in values.items()
    })