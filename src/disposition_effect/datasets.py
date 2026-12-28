"""Sample datasets."""

from __future__ import annotations

from importlib.resources import as_file, files
from typing import NamedTuple

import polars as pl

__all__ = [
    "DEAnalysis",
    "de_analysis",
    "investor",
    "marketprices",
    "portfolio_results",
    "portfolio_results_ts",
]


class DEAnalysis(NamedTuple):
    """Transactions and market prices of 10 investors."""

    transactions: pl.DataFrame
    marketprices: pl.DataFrame


def _load(name: str) -> pl.DataFrame:
    with as_file(files("disposition_effect") / "data" / f"{name}.parquet") as path:
        return pl.read_parquet(path)


def investor() -> pl.DataFrame:
    """Return the 19 transactions of a sample investor."""
    return _load("investor")


def marketprices() -> pl.DataFrame:
    """Return the market prices of the assets traded by the sample investor."""
    return _load("marketprices")


def portfolio_results() -> pl.DataFrame:
    """Return the gains and losses of the sample investor, computed with all the methods."""
    return _load("portfolio_results")


def portfolio_results_ts() -> pl.DataFrame:
    """Return the disposition effect over time of the sample investor."""
    return _load("portfolio_results_ts")


def de_analysis() -> DEAnalysis:
    """Return real transactions of 10 investors, with the market prices of the traded assets."""
    return DEAnalysis(_load("deanalysis_transactions"), _load("deanalysis_marketprices"))
