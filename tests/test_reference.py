"""Comparison with the results of the R package, exported by tools/export_reference.R."""

import warnings
from datetime import datetime
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from polars.testing import assert_frame_equal

import disposition_effect as de
from conftest import MANIFEST, REFERENCE, read_reference

ARGS = {
    "portfolio_driven_DE": "portfolio_driven_de",
    "time_series_DE": "time_series_de",
    "assets_time_series_DE": "assets_time_series_de",
}


def assert_same(left: pl.DataFrame, right: pl.DataFrame) -> None:
    counts = [c for c in right.columns if c.endswith("_count") and c[:2] in ("RG", "RL", "PG")]
    exact = [c for c in right.columns if not right.schema[c].is_float()] + counts
    assert left.columns == right.columns
    assert_frame_equal(left.select(exact), right.select(exact), check_exact=True)
    # abs_tol only covers rounding errors around zero
    assert_frame_equal(left, right, rel_tol=1e-9, abs_tol=1e-12)


def finite(df: pl.DataFrame) -> pl.DataFrame:
    """R returns an infinite minimum and maximum when all the values are missing."""
    return df.with_columns(
        pl.when(pl.selectors.float().is_infinite())
        .then(None)
        .otherwise(pl.selectors.float())
        .name.keep()
    )


@pytest.mark.parametrize("case", MANIFEST["cases"], ids=lambda c: c["name"])
def test_portfolio(case, investor, marketprices, de_analysis):
    name, tz = case["name"], case["tz"]
    if case["data"] is None:
        trx = read_reference(f"{name}.transactions", tz)
        mkt = read_reference(f"{name}.marketprices", tz)
    elif case["data"] == "investor":
        trx, mkt = investor, marketprices
    else:
        trx = de_analysis.transactions.filter(investor=case["data"].split(":")[1])
        mkt = de_analysis.marketprices
    args = {ARGS.get(k, k): v for k, v in case["args"].items()}

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        res = de.portfolio_compute(trx, mkt, **args)
    missing = [w for w in caught if "no market prices" in str(w.message)]
    assert len(missing) == case["missing_price_warnings"]

    assert_same(res.portfolio, read_reference(f"{name}.portfolio", tz))
    if args["method"] != "none":
        assert_same(de.disposition_compute(res.portfolio), read_reference(f"{name}.de"))
        summary = finite(read_reference(f"{name}.summary"))
        assert_same(de.disposition_summary(res.portfolio), summary)
    if args.get("time_series_de"):
        assert_same(res.timeseries, read_reference(f"{name}.timeseries", tz))
        summary = finite(read_reference(f"{name}.summary_ts"))
        assert_same(de.disposition_summary_ts(res.timeseries), summary)
    else:
        assert res.timeseries is None


T0, T1, T2 = datetime(2021, 1, 4, 9), datetime(2021, 1, 5, 10, 30), datetime(2021, 1, 7, 12)


def read_grid(name: str) -> pl.DataFrame:
    flags = {"allow_short": pl.String, "realized_only": pl.String}
    df = pl.read_csv(REFERENCE / f"{name}.csv", infer_schema_length=None, schema_overrides=flags)
    found = [c for c in flags if c in df.columns]
    assert all(set(df[c]) == {"TRUE", "FALSE"} for c in found)
    return df.with_columns(pl.col(c) == "TRUE" for c in found)


@pytest.mark.parametrize("method", ["count", "total", "value", "duration", "all"])
def test_realized_grid(method):
    for r in read_grid("grid_realized").iter_rows(named=True):
        args = (
            r["portfolio_quantity"],
            r["portfolio_price"],
            r["transaction_quantity"],
            r["transaction_price"],
            r["transaction_type"],
        )
        opts = {"allow_short": r["allow_short"], "realized_only": r["realized_only"]}
        if method == "all":
            df = de.realized_compute(*args, T0, T1, T2, "X", **opts)
            assert df.columns[0] == "asset" and df["asset"].to_list() == ["X"]
            res = df.drop("asset").row(0, named=True)
            assert len(res) == 16
        elif method == "duration":
            res = de.realized_duration(*args, T0, T1, T2, **opts)
        else:
            res = getattr(de, f"realized_{method}")(*args, **opts)
        assert res == pytest.approx({k: r[k] for k in res}, rel=1e-12), r


@pytest.mark.parametrize("method", ["count", "total", "value", "duration", "all"])
def test_paper_grid(method):
    for r in read_grid("grid_paper").iter_rows(named=True):
        args = (r["portfolio_quantity"], r["portfolio_price"], r["market_price"])
        opts = {"allow_short": r["allow_short"]}
        if method == "all":
            df = de.paper_compute(*([x] for x in args), T1, T2, ["X"], **opts)
            res = df.drop("asset").row(0, named=True)
            assert len(res) == 16
        elif method == "duration":
            res = de.paper_duration(*args, previous_datetime=T1, transaction_datetime=T2, **opts)
        else:
            res = getattr(de, f"paper_{method}")(*args, **opts)
        assert res == pytest.approx({k: r[k] for k in res}, rel=1e-12), r


@pytest.mark.filterwarnings("ignore:The .* datetime is not on a valid trading day")
def test_difftime_grid():
    grid = read_grid("grid_difftime")
    assert grid.height > 400
    for r in grid.iter_rows(named=True):
        start, end = datetime.fromisoformat(r["from"]), datetime.fromisoformat(r["to"])
        opts = {k: r[k] for k in ("pre_market", "after_market", "units")}
        zone = ZoneInfo(r["tz"])
        for tz in (None, zone):
            res = de.difftime_financial(start.replace(tzinfo=tz), end.replace(tzinfo=tz), **opts)
            assert res == pytest.approx(r["res"], rel=1e-9, abs=1e-12), r
