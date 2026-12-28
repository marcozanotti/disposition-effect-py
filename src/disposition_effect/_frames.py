"""Conversion and validation of the input data frames."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, TypeAlias

import polars as pl

if TYPE_CHECKING:
    import pandas as pd

    IntoFrame: TypeAlias = pl.DataFrame | pd.DataFrame
else:
    IntoFrame: TypeAlias = Any


def to_polars(data: IntoFrame, name: str) -> pl.DataFrame:
    """Return ``data`` as a Polars data frame. pandas is never imported here."""
    if isinstance(data, pl.DataFrame):
        return data
    if type(data).__module__.split(".")[0] == "pandas" and hasattr(data, "columns"):
        res = pl.from_pandas(data)
        if isinstance(res, pl.DataFrame):
            return res
    raise TypeError(
        f"{name} must be a Polars or pandas data frame, not {type(data).__name__}."
        + (" Call .collect() first." if isinstance(data, pl.LazyFrame) else "")
    )


def check_columns(df: pl.DataFrame, required: Sequence[str], name: str) -> None:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(
            f"{name} must contain columns {list(required)}. Can't find column(s) {missing}. "
            "Possibly misspelled column names?"
        )


def normalise(df: pl.DataFrame, name: str) -> pl.DataFrame:
    """Cast identifiers to strings, numbers to Float64 and datetimes to microseconds."""
    exprs = []
    for col in ("investor", "asset", "type"):
        if col in df.columns:
            exprs.append(pl.col(col).cast(pl.String))
    for col in ("quantity", "price"):
        if col in df.columns:
            if not (df.schema[col].is_numeric() or df.schema[col] == pl.Null):
                raise TypeError(f"Column '{col}' of {name} must be numeric, not {df.schema[col]}.")
            exprs.append(pl.col(col).cast(pl.Float64).fill_nan(None))
    if "datetime" in df.columns:
        dtype = df.schema["datetime"]
        if dtype == pl.Date or dtype == pl.Null:
            exprs.append(pl.col("datetime").cast(pl.Datetime("us")))
        elif isinstance(dtype, pl.Datetime):
            exprs.append(pl.col("datetime").dt.cast_time_unit("us"))
        else:
            raise TypeError(
                f"Column 'datetime' of {name} must be a date or a datetime, not {dtype}."
            )
    return df.with_columns(exprs)


def check_nulls(df: pl.DataFrame, columns: Sequence[str], name: str) -> None:
    bad = [c for c in columns if df[c].null_count() > 0]
    if bad:
        raise ValueError(f"{name} contains missing values in column(s) {bad}.")


def time_zone(df: pl.DataFrame) -> str | None:
    dtype = df.schema["datetime"]
    return dtype.time_zone if isinstance(dtype, pl.Datetime) else None


def check_time_zones(first: str | None, second: str | None, names: str) -> None:
    if (first is None) != (second is None):
        raise ValueError(
            f"The datetimes of {names} must either all have a time zone or all have none."
        )


def instants(datetimes: pl.Series) -> list[int]:
    """Microseconds since the epoch: they identify a moment and are used to compare datetimes."""
    return datetimes.cast(pl.Int64).to_list()


def wall_clock(datetimes: pl.Series) -> list[int]:
    """Microseconds since the epoch of the local clock: they are used to measure durations."""
    return datetimes.dt.replace_time_zone(None).cast(pl.Int64).to_list()
