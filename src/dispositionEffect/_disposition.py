"""Disposition effect and disposition difference."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from typing import Any, TypeAlias, overload

import polars as pl

from ._frames import IntoFrame, check_columns, to_polars
from ._gains import KINDS, METHODS

Values: TypeAlias = Sequence[float] | pl.Series
Aggregation: TypeAlias = str | Callable[[pl.Series], Any]

_STATISTICS: dict[str, Callable[[pl.Series], Any]] = {
    "min": lambda x: x.min(),
    "q1": lambda x: x.quantile(0.25, "linear"),
    "median": lambda x: x.median(),
    "q3": lambda x: x.quantile(0.75, "linear"),
    "mean": lambda x: x.mean(),
    "max": lambda x: x.max(),
    "std": lambda x: x.std(),
}
_SUMMARY = {
    "Min": "min",
    "Q1": "q1",
    "Median": "median",
    "Q3": "q3",
    "Mean": "mean",
    "Max": "max",
    "StDev": "std",
}


def scalar_effect(rg: float, rl: float, pg: float, pl_: float) -> float:
    """Disposition effect of single values, used within the loop over the transactions."""

    def ratio(realized: float, paper: float) -> float:
        total = realized + paper
        if total == 0 or math.isnan(total) or math.isinf(total):
            # the same as the vectorised version: 0/0 is 0, x/0 is infinite and x/Inf is 0
            if total == 0 and realized != 0:
                return math.copysign(math.inf, realized)
            return 0.0
        return realized / total

    return ratio(rg, pg) - abs(ratio(rl, pl_))


def _effect(rg: pl.Series, pg: pl.Series, rl: pl.Series, pl_: pl.Series) -> pl.Series:
    gains = (rg / (rg + pg)).fill_nan(0.0)
    losses = (rl / (rl + pl_)).abs().fill_nan(0.0)
    return gains - losses


def _series(*values: float | Values) -> tuple[list[pl.Series], bool]:
    scalar = all(isinstance(v, int | float) for v in values)
    series = [
        v.cast(pl.Float64)
        if isinstance(v, pl.Series)
        else pl.Series([v] if isinstance(v, int | float) else list(v), dtype=pl.Float64)
        for v in values
    ]
    lengths = {len(s) for s in series if len(s) != 1}
    if len(lengths) > 1:
        raise ValueError("All the arguments must have the same length.")
    return series, scalar


@overload
def disposition_effect(
    realized_gains: float, paper_gains: float, realized_losses: float, paper_losses: float
) -> float: ...
@overload
def disposition_effect(
    realized_gains: Values, paper_gains: Values, realized_losses: Values, paper_losses: Values
) -> pl.Series: ...
def disposition_effect(
    realized_gains: float | Values,
    paper_gains: float | Values,
    realized_losses: float | Values,
    paper_losses: float | Values,
) -> float | pl.Series:
    """Compute the disposition effect, `RG / (RG + PG) - RL / (RL + PL)`.

    Note that the order of the arguments is realized gains, paper gains, realized losses and paper
    losses. A ratio of 0/0 is 0, while missing values stay missing.

    Returns:
        A number if all the arguments are numbers, otherwise a Polars series.
    """
    (rg, pg, rl, pl_), scalar = _series(realized_gains, paper_gains, realized_losses, paper_losses)
    res = _effect(rg, pg, rl, pl_)
    return float(res[0]) if scalar else res.alias("disposition_effect")


@overload
def disposition_difference(gains: float, losses: float) -> float: ...
@overload
def disposition_difference(gains: Values, losses: Values) -> pl.Series: ...
def disposition_difference(gains: float | Values, losses: float | Values) -> float | pl.Series:
    """Compute the disposition difference, `gains - |losses|`.

    Returns:
        A number if both arguments are numbers, otherwise a Polars series.
    """
    (g, x), scalar = _series(gains, losses)
    res = g - x.abs()
    return float(res[0]) if scalar else res.alias("disposition_difference")


def _aggregate(x: pl.Series, fun: Aggregation) -> float | None:
    if isinstance(fun, str):
        if fun not in _STATISTICS:
            raise ValueError(f"aggregate_fun must be one of {list(_STATISTICS)} or a function.")
        fun = _STATISTICS[fun]
    value = fun(x)
    return None if value is None else float(value)


def _available(df: pl.DataFrame, methods: Sequence[str]) -> list[str]:
    found = [m for m in methods if all(f"{k}_{m}" in df.columns for k in KINDS)]
    if not found:
        raise ValueError(f"No columns with the gains and losses of methods {list(methods)}.")
    return found


def _results(df: pl.DataFrame, methods: Sequence[str], dispdiff_value: bool) -> list[pl.Series]:
    res = []
    for m in _available(df, methods):
        rg, rl, pg, pl_ = (df[f"{k}_{m}"].cast(pl.Float64) for k in KINDS)
        if m == "duration" or (m == "value" and dispdiff_value):
            res.append((rg - rl.abs()).alias(f"DD_{m}"))
        else:
            res.append(_effect(rg, pg, rl, pl_).alias(f"DE_{m}"))
    return res


def disposition_compute(
    gainslosses: IntoFrame,
    *,
    dispdiff_value: bool = False,
    aggregate_fun: Aggregation | None = None,
) -> pl.DataFrame:
    """Compute the disposition effect from the results of `portfolio_compute`.

    The disposition effect is computed for the methods `"count"`, `"total"` and `"value"`, and the
    disposition difference for `"duration"`.

    Args:
        gainslosses: The portfolio returned by `portfolio_compute`. With `portfolio_driven_de`,
            filter it by `type` first, since the two groups are not kept separate here.
        dispdiff_value: If `True` the disposition difference is also used for `"value"`.
        aggregate_fun: Aggregation of the assets' results into a single value: one of `"min"`,
            `"q1"`, `"median"`, `"q3"`, `"mean"`, `"max"` and `"std"`, that ignore missing
            values, or a function that takes a Polars series and returns a number.

    Returns:
        One row for each asset, or a single row if `aggregate_fun` is given.
    """
    df = to_polars(gainslosses, "gainslosses")
    check_columns(df, ("investor", "asset"), "gainslosses")
    res = _results(df, METHODS, dispdiff_value)
    if aggregate_fun is None:
        return df.select("investor", "asset").with_columns(res)
    return df.select(pl.col("investor").head(1)).with_columns(
        pl.Series(s.name, [_aggregate(s, aggregate_fun)], dtype=pl.Float64) for s in res
    )


def disposition_compute_ts(
    gainslosses: IntoFrame, *, aggregate_fun: Aggregation | None = None
) -> pl.DataFrame:
    """Compute the disposition effect of the methods `"count"` and `"value"` only.

    The arguments are the same as `disposition_compute`. The results do not contain the investor.
    """
    df = to_polars(gainslosses, "gainslosses")
    check_columns(df, ("asset",), "gainslosses")
    res = _results(df, ("count", "value"), False)
    if aggregate_fun is None:
        return df.select("asset").with_columns(res)
    return pl.DataFrame(
        [pl.Series(s.name, [_aggregate(s, aggregate_fun)], dtype=pl.Float64) for s in res]
    )


def _summary(investor: Any, results: Sequence[pl.Series], count: bool) -> pl.DataFrame:
    stats = [*_SUMMARY, "N"] if count else list(_SUMMARY)
    columns = [
        pl.Series("investor", [investor] * len(stats), dtype=pl.String),
        pl.Series("stat", stats),
    ]
    for s in results:
        values = [_aggregate(s, fun) for fun in _SUMMARY.values()]
        if count:
            values.append(float(len(s) - s.null_count()))
        columns.append(pl.Series(s.name, values, dtype=pl.Float64))
    return pl.DataFrame(columns)


def disposition_summary(gainslosses: IntoFrame, *, dispdiff_value: bool = False) -> pl.DataFrame:
    """Summary statistics of the disposition effect across assets.

    Args:
        gainslosses: The portfolio returned by `portfolio_compute`.
        dispdiff_value: See `disposition_compute`.

    Returns:
        One row for each statistic: minimum, quartiles, mean, maximum, standard deviation and
        number of observations. Missing values are ignored.
    """
    df = to_polars(gainslosses, "gainslosses")
    check_columns(df, ("investor", "asset"), "gainslosses")
    investor = df["investor"][0] if df.height else None
    return _summary(investor, _results(df, METHODS, dispdiff_value), count=True)


def disposition_summary_ts(de_timeseries: IntoFrame) -> pl.DataFrame:
    """Summary statistics of the disposition effect over time.

    Args:
        de_timeseries: The time series returned by `portfolio_compute`.

    Returns:
        One row for each statistic: minimum, quartiles, mean, maximum and standard deviation.
        Missing values are ignored.
    """
    df = to_polars(de_timeseries, "de_timeseries")
    check_columns(df, ("investor",), "de_timeseries")
    columns = [c for c in df.columns if re.search("D[ED]", c) and df.schema[c].is_numeric()]
    investor = df["investor"][0] if df.height else None
    return _summary(investor, [df[c] for c in columns], count=False)
