import json
from pathlib import Path

import polars as pl
import pytest

from disposition_effect import datasets

REFERENCE = Path(__file__).parent / "reference"
MANIFEST = json.loads((REFERENCE / "manifest.json").read_text())

TEXT = {"investor": pl.String, "asset": pl.String, "type": pl.String, "stat": pl.String}


def read_reference(name: str, tz: str = "UTC") -> pl.DataFrame:
    """Read a file exported from R: numbers as Float64, datetimes in the given time zone."""
    df = pl.read_csv(REFERENCE / f"{name}.csv", infer_schema=False)
    exprs = []
    for col in df.columns:
        if col == "datetime":
            utc = pl.col(col).str.to_datetime("%Y-%m-%dT%H:%M:%S", time_unit="us", time_zone="UTC")
            exprs.append(utc.dt.convert_time_zone(tz))
        elif col not in TEXT:
            exprs.append(pl.col(col).cast(pl.Float64))
    return df.with_columns(exprs)


@pytest.fixture(scope="session")
def investor() -> pl.DataFrame:
    return datasets.investor()


@pytest.fixture(scope="session")
def marketprices() -> pl.DataFrame:
    return datasets.marketprices()


@pytest.fixture(scope="session")
def portfolio_results() -> pl.DataFrame:
    return datasets.portfolio_results()


@pytest.fixture(scope="session")
def de_analysis() -> datasets.DEAnalysis:
    return datasets.de_analysis()
