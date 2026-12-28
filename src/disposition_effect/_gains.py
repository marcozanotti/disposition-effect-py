"""Realized and paper gains and losses."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any, NamedTuple

import polars as pl

from ._frames import IntoFrame, check_columns, normalise, to_polars
from ._time import market_seconds, parse_threshold, threshold_met, wall_clock_pair

METHODS = ("count", "total", "value", "duration")
KINDS = ("RG", "RL", "PG", "PL")
_RG, _RL, _PG, _PL = range(4)

Row = list[float]


def methods_of(method: str) -> tuple[str, ...]:
    """Single methods included in the ``method`` argument."""
    if method == "all":
        return METHODS
    if method not in METHODS:
        raise ValueError(f"method must be one of {[*METHODS, 'all']}, not {method!r}.")
    return (method,)


def result_columns(methods: Iterable[str]) -> list[str]:
    return [f"{kind}_{m}" for m in methods for kind in KINDS]


def expected_return(portfolio_price: float, price: float) -> float:
    diff = price - portfolio_price
    if portfolio_price == 0:
        return math.copysign(math.inf, diff) if diff != 0 else math.nan
    return diff / portfolio_price


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def paper_row(
    methods: Sequence[str],
    quantity: float,
    portfolio_price: float,
    price: float,
    hours: float,
    allow_short: bool,
) -> Row:
    """Paper gains and losses of an open position, four values for each method."""
    res = [0.0] * (4 * len(methods))
    direction = _sign(quantity)
    if direction == 0 or (direction < 0 and not allow_short):
        return res
    outcome = direction * _sign(price - portfolio_price)
    if outcome == 0:
        return res
    column = _PG if outcome > 0 else _PL
    for i, m in enumerate(methods):
        if m == "count":
            amount = 1.0
        elif m == "total":
            amount = abs(quantity)
        elif m == "value":
            amount = direction * expected_return(portfolio_price, price)
        else:
            amount = hours
        res[4 * i + column] = amount
    return res


def realized_row(
    methods: Sequence[str],
    quantity: float,
    portfolio_price: float,
    traded_quantity: float,
    price: float,
    trade_type: str,
    held_hours: float,
    hours: float,
    allow_short: bool,
    realized_only: bool,
) -> Row:
    """Gains and losses of the traded asset, four values for each method.

    A trade in the opposite direction of the position is realized, and what is left of the
    position is on paper. A trade in the same direction leaves the whole position on paper.
    """
    res = [0.0] * (4 * len(methods))
    direction = _sign(quantity)
    if direction == 0 or (direction < 0 and not allow_short):
        return res
    outcome = direction * _sign(price - portfolio_price)
    if outcome == 0:
        return res

    if (trade_type == "S") != (direction > 0):  # same direction, nothing is realized
        if realized_only:
            return res
        return paper_row(methods, quantity, portfolio_price, price, hours, allow_short)

    left = quantity + traded_quantity
    if direction * left > 0:
        if not realized_only:
            res = paper_row(methods, left, portfolio_price, price, hours, allow_short)
        realized_quantity = abs(traded_quantity)
    else:
        realized_quantity = abs(quantity)
    column = _RG if outcome > 0 else _RL
    for i, m in enumerate(methods):
        if m == "count":
            amount = 1.0
        elif m == "total":
            amount = realized_quantity
        elif m == "value":
            amount = direction * expected_return(portfolio_price, price)
        else:
            amount = held_hours
        res[4 * i + column] = amount
    return res


class Position(NamedTuple):
    """Position on an asset. The datetime is kept as a moment and as local wall-clock time."""

    quantity: float
    price: float
    instant: int
    wall: int


class Trade(NamedTuple):
    """A transaction, whose quantity is negative for sells."""

    type: str
    asset: str
    quantity: float
    price: float
    instant: int
    wall: int


def compute_gains(
    methods: Sequence[str],
    positions: Mapping[str, Position],
    prices: Mapping[str, float],
    trade: Trade,
    previous_wall: int,
    threshold: float,
    allow_short: bool,
) -> dict[str, Row]:
    """Gains and losses of the traded asset and of the open positions with a market price."""
    held = positions.get(trade.asset)
    is_held = held is not None and held.quantity != 0
    empty = {trade.asset: [0.0] * (4 * len(methods))}
    complete = threshold_met(previous_wall, trade.wall, threshold)

    others = []
    if complete:
        others = [
            a for a, p in positions.items() if a != trade.asset and p.quantity != 0 and a in prices
        ]
    if not is_held and not others:
        return empty

    with_duration = "duration" in methods
    hours = market_seconds(previous_wall, trade.wall) / 3_600 if with_duration else 0.0
    res = {}
    if is_held:
        assert held is not None
        res[trade.asset] = realized_row(
            methods,
            held.quantity,
            held.price,
            trade.quantity,
            trade.price,
            trade.type,
            market_seconds(held.wall, trade.wall) / 3_600 if with_duration else 0.0,
            hours,
            allow_short,
            not complete,
        )
    for a in others:
        p = positions[a]
        res[a] = paper_row(methods, p.quantity, p.price, prices[a], hours, allow_short)
    return res


def gains_frame(rows: Mapping[str, Row], methods: Sequence[str]) -> pl.DataFrame:
    data: dict[str, Any] = {"asset": list(rows)}
    for i, name in enumerate(result_columns(methods)):
        data[name] = [r[i] for r in rows.values()]
    schema = {"asset": pl.String} | dict.fromkeys(result_columns(methods), pl.Float64)
    return pl.DataFrame(data, schema=schema)


# public functions -----------------------------------------------------------------------------


def _check_type(transaction_type: str) -> None:
    if transaction_type not in ("B", "S"):
        raise ValueError(f"transaction_type must be 'B' or 'S', not {transaction_type!r}.")


def _hours(start: datetime, end: datetime) -> float:
    first, last = wall_clock_pair(start, end)
    return market_seconds(first, last) / 3_600


def _realized(
    method: str,
    portfolio_quantity: float,
    portfolio_price: float,
    transaction_quantity: float,
    transaction_price: float,
    transaction_type: str,
    allow_short: bool,
    realized_only: bool,
    held_hours: float = 0.0,
    hours: float = 0.0,
) -> dict[str, float]:
    _check_type(transaction_type)
    methods = methods_of(method)
    row = realized_row(
        methods,
        portfolio_quantity,
        portfolio_price,
        transaction_quantity,
        transaction_price,
        transaction_type,
        held_hours,
        hours,
        allow_short,
        realized_only,
    )
    return dict(zip(result_columns(methods), row, strict=True))


def realized_count(
    portfolio_quantity: float,
    portfolio_price: float,
    transaction_quantity: float,
    transaction_price: float,
    transaction_type: str,
    *,
    allow_short: bool = True,
    realized_only: bool = False,
) -> dict[str, float]:
    """Gains and losses of the traded asset as counts.

    Args:
        portfolio_quantity: Quantity held before the transaction, negative for short positions.
        portfolio_price: Average price of the position.
        transaction_quantity: Traded quantity, negative for sells.
        transaction_price: Traded price.
        transaction_type: `"B"` for buys and `"S"` for sells.
        allow_short: If `False` short positions have no gains and losses.
        realized_only: If `True` only realized gains and losses are computed.

    Returns:
        The values of `RG`, `RL`, `PG` and `PL`.
    """
    return _realized(
        "count",
        portfolio_quantity,
        portfolio_price,
        transaction_quantity,
        transaction_price,
        transaction_type,
        allow_short,
        realized_only,
    )


def realized_total(
    portfolio_quantity: float,
    portfolio_price: float,
    transaction_quantity: float,
    transaction_price: float,
    transaction_type: str,
    *,
    allow_short: bool = True,
    realized_only: bool = False,
) -> dict[str, float]:
    """Gains and losses of the traded asset as quantities. See `realized_count`."""
    return _realized(
        "total",
        portfolio_quantity,
        portfolio_price,
        transaction_quantity,
        transaction_price,
        transaction_type,
        allow_short,
        realized_only,
    )


def realized_value(
    portfolio_quantity: float,
    portfolio_price: float,
    transaction_quantity: float,
    transaction_price: float,
    transaction_type: str,
    *,
    allow_short: bool = True,
    realized_only: bool = False,
) -> dict[str, float]:
    """Gains and losses of the traded asset as returns. See `realized_count`."""
    return _realized(
        "value",
        portfolio_quantity,
        portfolio_price,
        transaction_quantity,
        transaction_price,
        transaction_type,
        allow_short,
        realized_only,
    )


def realized_duration(
    portfolio_quantity: float,
    portfolio_price: float,
    transaction_quantity: float,
    transaction_price: float,
    transaction_type: str,
    previous_transaction_datetime: datetime,
    previous_datetime: datetime,
    transaction_datetime: datetime,
    *,
    allow_short: bool = True,
    realized_only: bool = False,
) -> dict[str, float]:
    """Gains and losses of the traded asset as market hours.

    Realized durations start from `previous_transaction_datetime`, the datetime of the position,
    and paper durations from `previous_datetime`, the datetime of the investor's previous
    transaction. See `realized_count` for the other arguments.
    """
    return _realized(
        "duration",
        portfolio_quantity,
        portfolio_price,
        transaction_quantity,
        transaction_price,
        transaction_type,
        allow_short,
        realized_only,
        _hours(previous_transaction_datetime, transaction_datetime),
        _hours(previous_datetime, transaction_datetime),
    )


def realized_compute(
    portfolio_quantity: float,
    portfolio_price: float,
    transaction_quantity: float,
    transaction_price: float,
    transaction_type: str,
    previous_transaction_datetime: datetime,
    previous_datetime: datetime,
    transaction_datetime: datetime,
    transaction_asset: str,
    *,
    allow_short: bool = True,
    realized_only: bool = False,
    method: str = "all",
) -> pl.DataFrame:
    """Gains and losses of the traded asset, as a data frame with one row.

    `method` is one of `"count"`, `"total"`, `"value"`, `"duration"` and `"all"`. See
    `realized_count` and `realized_duration` for the other arguments.
    """
    with_duration = "duration" in methods_of(method)
    row = _realized(
        method,
        portfolio_quantity,
        portfolio_price,
        transaction_quantity,
        transaction_price,
        transaction_type,
        allow_short,
        realized_only,
        _hours(previous_transaction_datetime, transaction_datetime) if with_duration else 0.0,
        _hours(previous_datetime, transaction_datetime) if with_duration else 0.0,
    )
    return gains_frame({transaction_asset: list(row.values())}, methods_of(method))


def realized_empty(transaction_asset: str, *, method: str = "all") -> pl.DataFrame:
    """Data frame of gains and losses equal to zero for an asset."""
    methods = methods_of(method)
    return gains_frame({transaction_asset: [0.0] * (4 * len(methods))}, methods)


def _paper(
    method: str,
    portfolio_quantity: float,
    portfolio_price: float,
    market_price: float,
    allow_short: bool,
    hours: float = 0.0,
) -> dict[str, float]:
    row = paper_row(
        (method,), portfolio_quantity, portfolio_price, market_price, hours, allow_short
    )
    return dict(zip(result_columns((method,)), row, strict=True))


def paper_count(
    portfolio_quantity: float,
    portfolio_price: float,
    market_price: float,
    *,
    allow_short: bool = True,
) -> dict[str, float]:
    """Gains and losses of an open position as counts.

    Args:
        portfolio_quantity: Quantity held, negative for short positions.
        portfolio_price: Average price of the position.
        market_price: Market price of the asset.
        allow_short: If `False` short positions have no gains and losses.

    Returns:
        The values of `RG`, `RL`, `PG` and `PL`, where the realized ones are always zero.
    """
    return _paper("count", portfolio_quantity, portfolio_price, market_price, allow_short)


def paper_total(
    portfolio_quantity: float,
    portfolio_price: float,
    market_price: float,
    *,
    allow_short: bool = True,
) -> dict[str, float]:
    """Gains and losses of an open position as quantities. See `paper_count`."""
    return _paper("total", portfolio_quantity, portfolio_price, market_price, allow_short)


def paper_value(
    portfolio_quantity: float,
    portfolio_price: float,
    market_price: float,
    *,
    allow_short: bool = True,
) -> dict[str, float]:
    """Gains and losses of an open position as returns. See `paper_count`."""
    return _paper("value", portfolio_quantity, portfolio_price, market_price, allow_short)


def paper_duration(
    portfolio_quantity: float,
    portfolio_price: float,
    market_price: float,
    *,
    datetime_difference: float | None = None,
    previous_datetime: datetime | None = None,
    transaction_datetime: datetime | None = None,
    allow_short: bool = True,
) -> dict[str, float]:
    """Gains and losses of an open position as market hours.

    The duration is either `datetime_difference`, in hours, or the time between
    `previous_datetime` and `transaction_datetime`. See `paper_count` for the other arguments.
    """
    if datetime_difference is None:
        if previous_datetime is None or transaction_datetime is None:
            raise ValueError(
                "Either datetime_difference, or both previous_datetime and transaction_datetime, "
                "must be given."
            )
        datetime_difference = _hours(previous_datetime, transaction_datetime)
    return _paper(
        "duration",
        portfolio_quantity,
        portfolio_price,
        market_price,
        allow_short,
        datetime_difference,
    )


def paper_compute(
    portfolio_quantity: Sequence[float],
    portfolio_price: Sequence[float],
    market_price: Sequence[float],
    previous_datetime: datetime,
    transaction_datetime: datetime,
    assets: Sequence[str],
    *,
    allow_short: bool = True,
    method: str = "all",
) -> pl.DataFrame:
    """Gains and losses of several open positions, as a data frame with one row for each asset.

    The first three arguments and `assets` are sequences with the same length. `method` is one of
    `"count"`, `"total"`, `"value"`, `"duration"` and `"all"`.
    """
    methods = methods_of(method)
    if isinstance(assets, str):
        raise TypeError("assets must be a sequence of names, not a string.")
    if len(set(assets)) != len(assets):
        raise ValueError("assets must not contain duplicates.")
    hours = _hours(previous_datetime, transaction_datetime) if "duration" in methods else 0.0
    rows = {
        a: paper_row(methods, q, p, m, hours, allow_short)
        for a, q, p, m in zip(
            assets, portfolio_quantity, portfolio_price, market_price, strict=True
        )
    }
    return gains_frame(rows, methods)


def gains_losses(
    portfolio: IntoFrame,
    market_prices: IntoFrame,
    transaction_type: str,
    transaction_asset: str,
    transaction_quantity: float,
    transaction_price: float,
    transaction_datetime: datetime,
    previous_datetime: datetime,
    *,
    time_threshold: str = "0 mins",
    method: str = "all",
    allow_short: bool = False,
) -> pl.DataFrame:
    """Gains and losses of a whole portfolio at a single transaction.

    This is the core of `portfolio_compute`, meant for advanced uses such as real-time processing.

    Args:
        portfolio: The portfolio before the transaction, with columns `investor`, `asset`,
            `quantity`, `price` and `datetime`.
        market_prices: Market prices at the datetime of the transaction, with columns `asset` and
            `price`. Held assets without a price are left out of the results.
        transaction_type: `"B"` for buys and `"S"` for sells.
        transaction_asset: Name of the traded asset.
        transaction_quantity: Traded quantity, negative for sells.
        transaction_price: Traded price.
        transaction_datetime: Datetime of the transaction.
        previous_datetime: Datetime of the investor's previous transaction.
        time_threshold: If less time has passed from the previous transaction, only realized gains
            and losses are computed. See `portfolio_compute`.
        method: One of `"count"`, `"total"`, `"value"`, `"duration"` and `"all"`.
        allow_short: If `False` short positions have no gains and losses.

    Returns:
        One row for each asset, with columns `investor`, `asset` and the gains and losses.
    """
    methods = methods_of(method)
    _check_type(transaction_type)
    ptf = to_polars(portfolio, "portfolio")
    check_columns(ptf, ("investor", "asset", "quantity", "price", "datetime"), "portfolio")
    ptf = normalise(ptf, "portfolio")
    mkt = to_polars(market_prices, "market_prices")
    check_columns(mkt, ("asset", "price"), "market_prices")
    mkt = normalise(mkt.select("asset", "price"), "market_prices").drop_nulls()

    previous, current = wall_clock_pair(previous_datetime, transaction_datetime)
    positions = {}
    for r in ptf.filter(pl.col("quantity").is_not_null()).iter_rows(named=True):
        # the datetime of the position is only needed for the traded asset
        wall = 0
        if r["asset"] == transaction_asset and "duration" in methods and r["quantity"] != 0:
            wall, _ = wall_clock_pair(r["datetime"], transaction_datetime)
        positions[r["asset"]] = Position(r["quantity"], r["price"], 0, wall)

    trade = Trade(
        transaction_type, transaction_asset, transaction_quantity, transaction_price, 0, current
    )
    rows = compute_gains(
        methods,
        positions,
        dict(mkt.iter_rows()),
        trade,
        previous,
        parse_threshold(time_threshold),
        allow_short,
    )
    investor = ptf["investor"][0] if ptf.height else None
    return gains_frame(rows, methods).insert_column(
        0, pl.Series("investor", [investor] * len(rows), dtype=pl.String)
    )
