"""Computation of gains and losses along the transactions of an investor."""

from __future__ import annotations

import logging
import math
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import polars as pl

from ._disposition import scalar_effect
from ._frames import (
    IntoFrame,
    check_columns,
    check_nulls,
    check_time_zones,
    instants,
    normalise,
    time_zone,
    to_polars,
    wall_clock,
)
from ._gains import KINDS, METHODS, Position, Row, Trade, compute_gains, methods_of, result_columns
from ._prices import PRICE_COLUMNS, PriceIndex
from ._time import parse_threshold

logger = logging.getLogger("disposition_effect")

TRANSACTION_COLUMNS = ("investor", "type", "asset", "quantity", "price", "datetime")
_Results = dict[str, Row | None]


@dataclass(frozen=True)
class PortfolioResult:
    """Results of `portfolio_compute`.

    Attributes:
        portfolio: The final portfolio, with the gains and losses of each asset.
        timeseries: The disposition effect over time, or `None` if it was not requested.
    """

    portfolio: pl.DataFrame
    timeseries: pl.DataFrame | None = None


def evaluate_portfolio(portfolio: IntoFrame, market_prices: IntoFrame) -> float:
    """Compute the value of a portfolio, as the sum of `quantity * (market price - price)`.

    Args:
        portfolio: Data frame with columns `asset`, `quantity` and `price`.
        market_prices: Data frame with columns `asset` and `price`. If an asset has more than one
            price, the first one is used.

    Returns:
        The value of the portfolio. Assets without a market price are excluded.
    """
    ptf = to_polars(portfolio, "portfolio")
    check_columns(ptf, ("asset", "quantity", "price"), "portfolio")
    ptf = normalise(ptf.select("asset", "quantity", "price"), "portfolio")
    mkt = to_polars(market_prices, "market_prices")
    check_columns(mkt, ("asset", "price"), "market_prices")
    mkt = normalise(mkt.select("asset", "price"), "market_prices")
    prices = dict(mkt.unique("asset", keep="first").iter_rows())
    return math.fsum(
        q * (prices[a] - p) for a, q, p in ptf.iter_rows() if q and prices.get(a) is not None
    )


def _portfolio_value(positions: Mapping[str, Position], prices: Mapping[str, float]) -> float:
    return math.fsum(
        p.quantity * (prices[a] - p.price)
        for a, p in positions.items()
        if p.quantity != 0 and a in prices
    )


def update_position(position: Position | None, trade: Trade) -> Position:
    """Position on the traded asset after the transaction."""
    opened = Position(trade.quantity, trade.price, trade.instant, trade.wall)
    if position is None:
        return opened
    held = position.quantity
    quantity = held + trade.quantity
    if quantity == 0:  # closed
        return Position(0.0, 0.0, trade.instant, trade.wall)
    if held == 0:  # opened again
        return opened
    if (held > 0) == (trade.type == "B"):  # increased, the price is the weighted mean
        traded = abs(trade.quantity)
        price = (position.price * abs(held) + trade.price * traded) / (abs(held) + traded)
        return Position(quantity, price, position.instant, position.wall)
    if (held > 0) == (quantity > 0):  # reduced
        return position._replace(quantity=quantity)
    return Position(quantity, trade.price, trade.instant, trade.wall)  # reversed


def _add(results: _Results, new: Mapping[str, Row]) -> None:
    for asset, row in new.items():
        old = results[asset]
        results[asset] = row if old is None else [a + b for a, b in zip(old, row, strict=True)]


def _warn_inconsistent(rows: Mapping[str, Row], value_idx: int, where: str) -> None:
    """Gains must be positive and losses negative, unless prices are negative."""
    wrong = []
    for j, (kind, sign) in enumerate(zip(KINDS, (1, -1, 1, -1), strict=True)):
        assets = [a for a, r in rows.items() if sign * r[value_idx + j] < 0]
        if assets:
            symbol = "<" if sign > 0 else ">"
            wrong.append(f"{kind} value {symbol} 0 for asset(s) {', '.join(assets)}")
    if wrong:
        warnings.warn(f"{where}: {'; '.join(wrong)}.", stacklevel=3)


class _TimeSeries:
    """Disposition effect after each transaction, overall and for the chosen assets."""

    def __init__(self, methods: Sequence[str], assets: Sequence[str]) -> None:
        # position of the first value of each method within the rows of results
        self._methods = [(m, 4 * i) for i, m in enumerate(methods) if m in ("count", "value")]
        self._assets = assets
        names = [f"{ts}_{m}" for m, _ in self._methods for ts in ("DETs", "DEts")]
        for m, _ in self._methods:
            names += sorted(f"{a}_{ts}_{m}" for a in assets for ts in ("DETs", "DEts"))
        self.columns: dict[str, list[float | None]] = {n: [] for n in names}

    @staticmethod
    def _of(row: Row | None, i: int) -> float | None:
        return None if row is None else scalar_effect(row[i], row[i + 1], row[i + 2], row[i + 3])

    def _mean(self, rows: Mapping[str, Row | None], i: int) -> float | None:
        values = [scalar_effect(*r[i : i + 4]) for r in rows.values() if r is not None]
        return sum(values) / len(values) if values else None

    def skip(self) -> None:
        for values in self.columns.values():
            values.append(None)

    def update(self, results: _Results, gains: Mapping[str, Row] | None) -> None:
        gains = gains or {}
        for m, i in self._methods:
            self.columns[f"DETs_{m}"].append(self._mean(results, i))
            self.columns[f"DEts_{m}"].append(self._mean(gains, i))
            for a in self._assets:
                self.columns[f"{a}_DETs_{m}"].append(self._of(results[a], i))
                self.columns[f"{a}_DEts_{m}"].append(self._of(gains.get(a), i))


def _prepare(
    portfolio_transactions: IntoFrame, market_prices: IntoFrame
) -> tuple[pl.DataFrame, pl.DataFrame]:
    trx = to_polars(portfolio_transactions, "portfolio_transactions")
    check_columns(trx, TRANSACTION_COLUMNS, "portfolio_transactions")
    trx = normalise(trx.select(TRANSACTION_COLUMNS), "portfolio_transactions")
    if trx.height == 0:
        raise ValueError("portfolio_transactions is empty.")
    check_nulls(trx, TRANSACTION_COLUMNS, "portfolio_transactions")
    if not trx["type"].is_in(["B", "S"]).all():
        raise ValueError("Column 'type' of portfolio_transactions must contain 'B' or 'S' only.")
    n_investors = trx["investor"].n_unique()
    if n_investors > 1:
        raise ValueError(
            f"portfolio_transactions contains {n_investors} investors, but portfolio_compute works "
            "on one investor at a time. Split the data first, for instance with "
            "transactions.partition_by('investor')."
        )

    mkt = to_polars(market_prices, "market_prices")
    check_columns(mkt, PRICE_COLUMNS, "market_prices")
    mkt = normalise(mkt.select(PRICE_COLUMNS), "market_prices")
    check_time_zones(time_zone(trx), time_zone(mkt), "portfolio_transactions and market_prices")
    # only the prices of the traded assets are needed
    mkt = mkt.filter(pl.col("asset").is_in(trx["asset"].unique().to_list()))
    check_nulls(mkt, PRICE_COLUMNS, "market_prices")
    return trx, mkt


def portfolio_compute(
    portfolio_transactions: IntoFrame,
    market_prices: IntoFrame,
    *,
    method: str = "count",
    allow_short: bool = True,
    time_threshold: str = "0 mins",
    exact_market_prices: bool = True,
    portfolio_driven_de: bool = False,
    time_series_de: bool = False,
    assets_time_series_de: str | Sequence[str] | None = None,
) -> PortfolioResult:
    """Compute the realized and paper gains and losses of an investor.

    Args:
        portfolio_transactions: Transactions of one investor, sorted by time, with columns
            `investor`, `type` (`"B"` for buys and `"S"` for sells), `asset`, `quantity`, `price`
            and `datetime`. Either a Polars or a pandas data frame.
        market_prices: Market prices of the traded assets, with columns `asset`, `datetime` and
            `price`. Either a Polars or a pandas data frame.
        method: How gains and losses are measured: `"count"`, `"total"` (quantities), `"value"`
            (returns), `"duration"` (market hours), `"all"`, or `"none"` to only update the
            portfolio.
        allow_short: If `False` short positions have no gains and losses.
        time_threshold: If less time has passed from the previous transaction, only realized gains
            and losses are computed. A number and one of `"secs"`, `"mins"`, `"hours"`, `"days"`
            and `"weeks"`, for instance `"5 mins"`. It is evaluated in market hours: see
            `difftime_financial`.
        exact_market_prices: If `True` the market prices must be available at the datetime of each
            transaction, otherwise the last price before it is used.
        portfolio_driven_de: If `True` gains and losses are computed separately for the
            transactions made when the portfolio value is positive and when it is negative.
        time_series_de: If `True` the disposition effect is also computed after each transaction,
            for the methods `"count"` and `"value"`.
        assets_time_series_de: Assets for which the disposition effect over time is also computed.

    Returns:
        The final portfolio with the gains and losses of each asset and, if requested, the
        disposition effect over time.

    Raises:
        ValueError: If the data or the arguments are not valid, or if there is more than one
            investor.
    """
    if method != "none" and method not in (*METHODS, "all"):
        raise ValueError(f"method must be one of {[*METHODS, 'all', 'none']}, not {method!r}.")
    methods = () if method == "none" else methods_of(method)
    threshold = parse_threshold(time_threshold)
    trx, mkt = _prepare(portfolio_transactions, market_prices)

    if time_series_de and method in ("total", "duration", "none"):
        warnings.warn(
            "time_series_de is not available for methods 'total', 'duration' and 'none': ignored.",
            stacklevel=2,
        )
        time_series_de = False
    if time_series_de and portfolio_driven_de:
        warnings.warn(
            "time_series_de is not available with portfolio_driven_de: ignored.", stacklevel=2
        )
        time_series_de = False
    assets = sorted(trx["asset"].unique().to_list())
    ts_assets: list[str] = []
    if assets_time_series_de is not None:
        if not time_series_de:
            warnings.warn(
                "assets_time_series_de can only be used with time_series_de: ignored.", stacklevel=2
            )
        else:
            if isinstance(assets_time_series_de, str):
                assets_time_series_de = [assets_time_series_de]
            ts_assets = sorted(set(assets_time_series_de))
            unknown = [a for a in ts_assets if a not in assets]
            if unknown or not ts_assets:
                raise ValueError(
                    "assets_time_series_de must contain assets of portfolio_transactions"
                    + (f", but {unknown} are not." if unknown else ".")
                )
    if methods and not exact_market_prices:
        logger.info(
            "exact_market_prices is False: results may be unreliable when transactions are rare."
        )

    investor = trx["investor"][0]
    index = PriceIndex(mkt) if methods else None
    positions: dict[str, Position] = {}
    # results by sign of the portfolio value, or a single one
    groups = ("positive", "negative") if portfolio_driven_de else ("",)
    results: dict[str, _Results] = {g: dict.fromkeys(assets) for g in groups}
    series = _TimeSeries(methods, ts_assets) if time_series_de else None

    trades = [
        Trade(t, a, -q if t == "S" else q, p, instant, wall)
        for t, a, q, p, instant, wall in zip(
            trx["type"].to_list(),
            trx["asset"].to_list(),
            trx["quantity"].to_list(),
            trx["price"].to_list(),
            instants(trx["datetime"]),
            wall_clock(trx["datetime"]),
            strict=True,
        )
    ]
    for i, trade in enumerate(trades):
        gains = None
        if index is not None and any(p.quantity != 0 for p in positions.values()):
            others = [a for a, p in positions.items() if p.quantity != 0 and a != trade.asset]
            prices = index.find(others, trade.instant, exact_market_prices)
            missing = sorted(a for a in others if a not in prices)
            if missing:
                warnings.warn(
                    f"Investor {investor}, transaction {i + 1}, datetime {trx['datetime'][i]}: no "
                    f"market prices available for asset(s) {', '.join(missing)}.",
                    stacklevel=2,
                )
            gains = compute_gains(
                methods,
                positions,
                prices,
                trade,
                trades[i - 1].wall,
                threshold,
                allow_short,
            )
            if "value" in methods:
                where = f"Investor {investor}, transaction {i + 1}"
                _warn_inconsistent(gains, 4 * methods.index("value"), where)
            group = groups[0]
            if portfolio_driven_de:
                value = _portfolio_value(positions, prices | {trade.asset: trade.price})
                group = "positive" if value >= 0 else "negative"
            _add(results[group], gains)

        positions[trade.asset] = update_position(positions.get(trade.asset), trade)

        if series is not None:
            if i == 0:
                series.skip()
            else:
                series.update(results[groups[0]], gains)

    portfolio = _portfolio_frame(investor, assets, positions, trx.schema["datetime"])
    if methods:
        portfolio = _join_results(portfolio, assets, results, methods, trx)
    timeseries = None
    if series is not None:
        schema = dict.fromkeys(series.columns, pl.Float64)
        timeseries = trx.select("investor", "datetime").hstack(
            pl.DataFrame(series.columns, schema=schema)
        )
    return PortfolioResult(portfolio, timeseries)


def _portfolio_frame(
    investor: str, assets: Sequence[str], positions: Mapping[str, Position], dtype: Any
) -> pl.DataFrame:
    final = [positions[a] for a in assets]
    return pl.DataFrame(
        [
            pl.Series("investor", [investor] * len(assets), dtype=pl.String),
            pl.Series("asset", assets, dtype=pl.String),
            pl.Series("quantity", [p.quantity for p in final], dtype=pl.Float64),
            pl.Series("price", [p.price for p in final], dtype=pl.Float64),
            pl.Series("datetime", [p.instant for p in final], dtype=pl.Int64).cast(dtype),
        ]
    )


def _join_results(
    portfolio: pl.DataFrame,
    assets: Sequence[str],
    results: Mapping[str, _Results],
    methods: Sequence[str],
    trx: pl.DataFrame,
) -> pl.DataFrame:
    counts = dict(trx["asset"].value_counts().iter_rows())
    names = result_columns(methods)
    # the values are averaged over the number of transactions of each asset
    scale: list[Callable[[float, str], float]] = [
        (lambda x, a: x / counts[a]) if n.endswith("_value") else (lambda x, a: x) for n in names
    ]
    rows = [(a, g, results[g][a]) for a in assets for g in results]
    data: dict[str, list[Any]] = {"asset": [a for a, _, _ in rows]}
    schema: dict[str, Any] = {"asset": pl.String}
    if len(results) > 1:
        data["type"] = [g for _, g, _ in rows]
        schema["type"] = pl.String
    for j, n in enumerate(names):
        data[n] = [None if r is None else scale[j](r[j], a) for a, _, r in rows]
        schema[n] = pl.Float64
    res = pl.DataFrame(data, schema=schema)
    return portfolio.join(res, on="asset", how="left", maintain_order="left_right")
