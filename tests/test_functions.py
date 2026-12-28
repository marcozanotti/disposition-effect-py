"""Unit tests, including those of the R package."""

import math
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from polars.testing import assert_frame_equal, assert_series_equal

import disposition_effect as de
from disposition_effect._disposition import scalar_effect


def at(text, tz=None):
    return datetime.fromisoformat(f"2021-01-{text}").replace(tzinfo=tz)


# difftime_financial ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "end", "hours"),
    [
        ("04 09:00", "04 18:00", 9),
        ("04 09:00", "05 18:00", 23),
        ("08 20:00", "11 10:00", 4),  # across a weekend
        ("04 10:00", "25 10:00", 210),  # three weeks
        ("04 23:00", "05 06:00", 0),  # after market to before pre-market
        ("04 10:00", "05 06:00", 12),
    ],
)
def test_difftime(start, end, hours):
    for tz in (None, UTC, ZoneInfo("America/New_York")):
        assert de.difftime_financial(at(start, tz), at(end, tz)) == hours
    minutes = de.difftime_financial(at(start), at(end), units="mins")
    assert minutes == pytest.approx(hours * 60)
    days = de.difftime_financial(at(start), at(end), units="days")
    assert days == pytest.approx(hours / 24)


def test_difftime_market_hours():
    res = de.difftime_financial(at("04 10:00"), at("06 10:00"), pre_market=9, after_market=17)
    assert res == 16


def test_difftime_uses_time_zone_of_end():
    end = at("05 10:00", ZoneInfo("America/New_York"))
    start = at("04 10:00", ZoneInfo("America/New_York"))
    assert de.difftime_financial(start.astimezone(UTC), end) == 14


@pytest.mark.filterwarnings("ignore:The .* datetime is not on")
def test_difftime_weekend():
    with pytest.warns(UserWarning, match="start datetime"):
        assert de.difftime_financial(at("09 12:00"), at("12 10:00")) == 12
    with pytest.warns(UserWarning, match="end datetime"):
        assert de.difftime_financial(at("09 12:00"), at("10 12:00")) == 0


def test_difftime_errors():
    with pytest.raises(ValueError, match="earlier date"):
        de.difftime_financial(at("06 10:00"), at("04 10:00"))
    with pytest.raises(ValueError, match="time zone"):
        de.difftime_financial(at("04 10:00"), at("05 10:00", UTC))
    with pytest.raises(ValueError, match="units"):
        de.difftime_financial(at("04 10:00"), at("05 10:00"), units="months")


# closest_market_price -------------------------------------------------------------------------

PRICES = pl.DataFrame(
    {
        "asset": ["A", "A", "A", "B", "B", "B"],
        "datetime": [datetime(y, 1, 1, 10, m) for y, m in ((2021, 30), (2021, 45), (2022, 30)) * 2],
        "price": [10.0, 100.0, 5.0, 1.0, 0.5, 2.0],
    }
)


def test_closest_market_price():
    when = datetime(2021, 1, 1, 11)
    res = de.closest_market_price(["B", "A"], when, PRICES)
    assert_frame_equal(res, PRICES[[1, 4]])
    assert_frame_equal(de.closest_market_price(["A", "B"], when, PRICES.reverse()), res)
    assert de.closest_market_price("A", datetime(2021, 1, 1, 10, 40), PRICES)["price"][0] == 10
    moved = de.closest_market_price("A", when, PRICES, substitute_datetime=True)
    assert moved["datetime"].to_list() == [when]
    assert moved.schema == PRICES.schema


def test_closest_market_price_exact():
    assert de.closest_market_price("A", datetime(2021, 1, 1, 11), PRICES, exact=True).is_empty()
    res = de.closest_market_price("A", datetime(2021, 1, 1, 10, 45), PRICES, exact=True)
    assert res["price"].to_list() == [100]


def test_closest_market_price_not_found():
    assert de.closest_market_price("C", datetime(2021, 1, 1, 11), PRICES).is_empty()
    assert de.closest_market_price("A", datetime(2020, 1, 1), PRICES).is_empty()


def test_closest_market_price_time_zones():
    aware = PRICES.with_columns(pl.col("datetime").dt.replace_time_zone("UTC"))
    when = datetime(2021, 1, 1, 11, 40, tzinfo=ZoneInfo("Europe/Rome"))  # 10:40 UTC
    assert de.closest_market_price("A", when, aware)["price"].to_list() == [10]
    with pytest.raises(ValueError, match="time zone"):
        de.closest_market_price("A", when, PRICES)


# evaluate_portfolio ---------------------------------------------------------------------------


def test_evaluate_portfolio():
    p = pl.DataFrame(
        {
            "asset": list("ABCDEF"),
            "quantity": [0, 2, 2, 2, 2, None],
            "price": [0, 15, 10, 15, 10, None],
        }
    )
    m = pl.DataFrame({"asset": list("ABCDEF"), "price": [5, 10, 15, 10, 15, 5]})
    assert de.evaluate_portfolio(p, m) == 0
    assert de.evaluate_portfolio(p[[0, 1, 3]], m) == -20
    assert de.evaluate_portfolio(p[[0, 2, 4]], m) == 20
    assert de.evaluate_portfolio(p[[0, 2, 4]], pl.concat([m, m])) == 20


def test_evaluate_portfolio_missing_prices():
    p = pl.DataFrame({"asset": list("ABC"), "quantity": [10, 10, 10], "price": [1, 100, 5]})
    m = pl.DataFrame({"asset": ["A", "C"], "price": [2, 6]})
    assert de.evaluate_portfolio(p, m) == 20
    assert de.evaluate_portfolio(p, m.clear()) == 0


# gains and losses -----------------------------------------------------------------------------

PORTFOLIO = pl.DataFrame(
    {
        "investor": "x",
        "asset": ["A", "B", "C"],
        "quantity": [10.0, 5.0, None],
        "price": [1.0, 2.0, None],
        "datetime": [at("04 10:00"), at("04 11:00"), None],
    }
)
MARKET = pl.DataFrame({"asset": ["B", "A"], "price": [1.0, 3.0]})


def test_gains_losses():
    args = (PORTFOLIO, MARKET, "S", "A", -4, 2.0, at("04 13:00"), at("04 11:00"))
    res = de.gains_losses(*args)
    assert res["asset"].to_list() == ["A", "B"]
    assert res["RG_count"].to_list() == [1, 0]
    assert res["RG_total"].to_list() == [4, 0]
    assert res["PG_total"].to_list() == [6, 0]
    assert res["RG_duration"].to_list() == [3, 0]
    assert res["PL_duration"].to_list() == [0, 2]
    assert res["PL_value"].to_list() == [0, -0.5]
    # below the threshold, only what is realized
    res = de.gains_losses(*args, time_threshold="3 hours", method="count")
    assert res.columns == ["investor", "asset", "RG_count", "RL_count", "PG_count", "PL_count"]
    assert res.rows() == [("x", "A", 1, 0, 0, 0)]


def test_gains_losses_traded_asset_not_held():
    args = (PORTFOLIO, MARKET, "B", "C", 4, 2.0, at("04 13:00"), at("04 11:00"))
    res = de.gains_losses(*args, method="count")
    assert res.rows() == [("x", "A", 0, 0, 1, 0), ("x", "B", 0, 0, 0, 1)]
    res = de.gains_losses(*args, method="count", time_threshold="3 hours")
    assert res.rows() == [("x", "C", 0, 0, 0, 0)]


def test_realized_empty():
    assert de.realized_empty("A", method="count").row(0) == ("A", 0, 0, 0, 0)
    assert de.realized_empty("A").width == 17


def test_portfolio_price_of_zero():
    assert de.paper_value(1, 0, 2)["PG_value"] == math.inf
    assert de.paper_value(1, 0, 0)["PG_value"] == 0


def test_gains_errors():
    with pytest.raises(ValueError, match="transaction_type"):
        de.realized_count(1, 1, 1, 1, "Buy")
    with pytest.raises(ValueError, match="method"):
        de.realized_empty("A", method="none")
    with pytest.raises(ValueError, match="datetime_difference"):
        de.paper_duration(1, 1, 2)
    assert de.paper_duration(1, 1, 2, datetime_difference=3)["PG_duration"] == 3


# disposition effect ---------------------------------------------------------------------------


def test_disposition_effect():
    assert de.disposition_effect(1, 1, 0.5, 0.5) == 0
    res = de.disposition_effect([1, 2], [2, 1], [4, 8], [8, 4])
    assert res.to_list() == pytest.approx([0, 0])
    assert de.disposition_effect(0, 0, 0, 0) == 0
    assert de.disposition_effect([1, None], [1, 1], [0, 0], [0, 0]).to_list() == [0.5, None]
    with pytest.raises(ValueError, match="same length"):
        de.disposition_effect([1, 2], [1, 2, 3], 1, 1)


def test_disposition_difference():
    assert de.disposition_difference(1, 1) == 0
    assert de.disposition_difference([1, 2], [2, 1]).to_list() == [-1, 1]
    assert de.disposition_difference(1, -3) == -2


def test_scalar_effect_is_the_same_as_the_vectorised_one():
    values = [0.0, 1.0, -1.0, 2.5, math.inf]
    for rg in values:
        for pg in values:
            for rl in values:
                for p in values:
                    expected = de.disposition_effect(rg, pg, rl, p)
                    res = scalar_effect(rg, rl, pg, p)
                    assert res == expected or (math.isnan(res) and math.isnan(expected))


def test_disposition_compute(portfolio_results):
    res = de.disposition_compute(portfolio_results)[:2]
    expected = pl.DataFrame(
        {
            "investor": "4273N",
            "asset": ["ACO", "AST"],
            "DE_count": [0.1428571, -1],
            "DE_total": [0.04094631, -1],
            "DE_value": [0.22469836, -1],
            "DD_duration": [439.9, -165.1167],
        }
    )
    assert_frame_equal(res, expected, rel_tol=1e-5)
    two = portfolio_results[:2]
    mean = de.disposition_compute(two, aggregate_fun="mean")
    assert_frame_equal(
        mean, expected.group_by("investor").agg(pl.selectors.float().mean()), rel_tol=1e-5
    )
    assert_frame_equal(de.disposition_compute(two, aggregate_fun=lambda x: x.mean()), mean)
    difference = de.disposition_compute(portfolio_results, dispdiff_value=True)
    assert_series_equal(
        difference["DD_value"],
        portfolio_results["RG_value"] - portfolio_results["RL_value"].abs(),
        check_names=False,
    )
    with pytest.raises(ValueError, match="No columns"):
        de.disposition_compute(portfolio_results[:, :5])
    with pytest.raises(ValueError, match="aggregate_fun"):
        de.disposition_compute(portfolio_results, aggregate_fun="mode")


def test_disposition_compute_ts(portfolio_results):
    full = de.disposition_compute(portfolio_results)
    res = de.disposition_compute_ts(portfolio_results)
    assert_frame_equal(res, full.select("asset", "DE_count", "DE_value"))
    mean = de.disposition_compute_ts(portfolio_results, aggregate_fun="mean")
    assert_frame_equal(mean, full.select(pl.col("DE_count", "DE_value").mean()))
    with pytest.raises(ValueError, match="No columns"):
        de.disposition_compute_ts(portfolio_results[:, :5])


def test_disposition_summary_ignores_nulls(portfolio_results):
    with_null = portfolio_results.with_columns(
        pl.when(pl.col("asset") != "ACO").then("RG_count").alias("RG_count")
    )
    res = de.disposition_summary(with_null).filter(stat="N")
    assert res["DE_count"].item() == portfolio_results.height - 1
    assert res["DE_value"].item() == portfolio_results.height
