"""Arguments and inputs of portfolio_compute."""

import logging
import subprocess
import sys
from datetime import datetime, timedelta

import pandas as pd
import polars as pl
import pytest
from polars.testing import assert_frame_equal

import disposition_effect as de


def naive(df):
    return df.with_columns(pl.col("datetime").dt.replace_time_zone(None))


def test_pandas_gives_the_same_results(investor, marketprices, portfolio_results):
    opts = {"method": "all", "time_series_de": True}
    expected = de.portfolio_compute(investor, marketprices, **opts)
    trx, mkt = investor.to_pandas(), marketprices.to_pandas()
    for index in (trx, trx.set_index(trx.index[::-1])):
        res = de.portfolio_compute(index, mkt, **opts)
        assert_frame_equal(res.portfolio, expected.portfolio)
        assert_frame_equal(res.timeseries, expected.timeseries)
    assert_frame_equal(
        de.disposition_summary(portfolio_results.to_pandas()),
        de.disposition_summary(portfolio_results),
    )
    # NaN is the missing value of pandas
    ptf = pd.DataFrame({"asset": ["A", "B"], "quantity": [1, None], "price": [1, None]})
    prices = pd.DataFrame({"asset": ["A", "B"], "price": [3, 3]})
    assert de.evaluate_portfolio(ptf, prices) == 2


def test_pandas_is_not_required():
    code = """
import sys
sys.modules["pandas"] = None
sys.modules["pyarrow"] = None
sys.modules["numpy"] = None
import disposition_effect as de
res = de.portfolio_compute(de.datasets.investor(), de.datasets.marketprices(), method="all")
assert de.disposition_summary(res.portfolio).height == 8
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_time_units_and_missing_time_zone(investor, marketprices):
    expected = de.portfolio_compute(investor, marketprices, method="all").portfolio
    for unit in ("ms", "us", "ns"):
        cast = pl.col("datetime").dt.cast_time_unit(unit)
        res = de.portfolio_compute(
            investor.with_columns(cast), marketprices.with_columns(cast), method="all"
        )
        assert_frame_equal(res.portfolio, expected)
    res = de.portfolio_compute(naive(investor), naive(marketprices), method="all")
    assert_frame_equal(res.portfolio, naive(expected))


def test_market_prices_in_another_time_zone(investor, marketprices):
    moved = marketprices.with_columns(pl.col("datetime").dt.convert_time_zone("Asia/Tokyo"))
    assert_frame_equal(
        de.portfolio_compute(investor, moved, method="all").portfolio,
        de.portfolio_compute(investor, marketprices, method="all").portfolio,
    )


def test_inputs_are_not_modified(investor, marketprices):
    before = investor.clone(), marketprices.clone()
    de.portfolio_compute(investor, marketprices, method="all")
    assert_frame_equal(investor, before[0])
    assert_frame_equal(marketprices, before[1])


def test_other_columns_and_unused_assets_are_ignored(investor, marketprices):
    unused = pl.DataFrame(
        {"asset": ["OTHER"], "datetime": [None], "price": [None]}, schema=marketprices.schema
    )
    res = de.portfolio_compute(
        investor.with_columns(note=pl.lit("x")), pl.concat([marketprices, unused])
    )
    assert_frame_equal(res.portfolio, de.portfolio_compute(investor, marketprices).portfolio)


def test_similar_asset_names(marketprices):
    start = datetime(2021, 1, 4, 10)
    times = [start + timedelta(hours=i) for i in range(4)]
    trx = pl.DataFrame(
        {
            "investor": "x",
            "type": ["B", "B", "S", "S"],
            "asset": ["B", "AB", "B", "AB"],
            "quantity": 10,
            "price": [1.0, 1.0, 2.0, 0.5],
            "datetime": times,
        }
    )
    mkt = pl.DataFrame({"asset": ["AB", "B"]}).join(pl.DataFrame({"datetime": times}), how="cross")
    mkt = mkt.with_columns(price=pl.Series([1.0, 1.1, 0.9, 0.5, 1.0, 1.2, 2.0, 2.0]))
    opts = {"method": "all", "time_series_de": True}
    both = de.portfolio_compute(trx, mkt, **opts, assets_time_series_de=["AB", "B"]).timeseries
    for a in ("AB", "B"):
        one = de.portfolio_compute(trx, mkt, **opts, assets_time_series_de=a).timeseries
        assert_frame_equal(both.select(one.columns), one)


def test_errors(investor, marketprices):
    compute = de.portfolio_compute
    with pytest.raises(ValueError, match="investors"):
        compute(pl.concat([investor, investor.with_columns(investor=pl.lit("y"))]), marketprices)
    with pytest.raises(ValueError, match=r"Can't find column\(s\) \['type'\]"):
        compute(investor.rename({"type": "types"}), marketprices)
    with pytest.raises(ValueError, match=r"market_prices must contain"):
        compute(investor, marketprices.rename({"asset": "assets"}))
    with pytest.raises(ValueError, match="'B' or 'S'"):
        compute(investor.with_columns(type=pl.lit("Buy")), marketprices)
    with pytest.raises(ValueError, match="method"):
        compute(investor, marketprices, method="new")
    for threshold in ("1 month", "5mins", "mins", "-1 hours"):
        with pytest.raises(ValueError, match="time_threshold"):
            compute(investor, marketprices, time_threshold=threshold)
    for assets in ("AC", []):
        with pytest.raises(ValueError, match="assets_time_series_de"):
            compute(investor, marketprices, time_series_de=True, assets_time_series_de=assets)
    with pytest.raises(ValueError, match="time zone"):
        compute(investor, naive(marketprices))
    with pytest.raises(ValueError, match="empty"):
        compute(investor.clear(), marketprices)
    with pytest.raises(ValueError, match="missing values"):
        compute(investor.with_columns(price=pl.lit(None)), marketprices)
    with pytest.raises(TypeError, match="datetime"):
        compute(investor.with_columns(pl.col("datetime").cast(pl.String)), marketprices)
    with pytest.raises(TypeError, match="collect"):
        compute(investor.lazy(), marketprices)
    with pytest.raises(TypeError, match="not dict"):
        compute({}, marketprices)


def test_warnings(investor, marketprices):
    for method in ("total", "duration", "none"):
        with pytest.warns(UserWarning, match="time_series_de is not available"):
            res = de.portfolio_compute(investor, marketprices, method=method, time_series_de=True)
        assert res.timeseries is None
    with pytest.warns(UserWarning, match="portfolio_driven_de"):
        de.portfolio_compute(investor, marketprices, portfolio_driven_de=True, time_series_de=True)
    with pytest.warns(UserWarning, match="can only be used"):
        de.portfolio_compute(investor, marketprices, assets_time_series_de="AC")
    with pytest.warns(UserWarning, match="no market prices"):
        de.portfolio_compute(investor, marketprices[60:])


def test_inexact_prices_are_logged(investor, marketprices, caplog):
    with caplog.at_level(logging.INFO, logger="disposition_effect"):
        de.portfolio_compute(investor, marketprices, exact_market_prices=False)
    assert "unreliable" in caplog.text
