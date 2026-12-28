"""Search of market prices."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Sequence
from datetime import datetime

import polars as pl

from ._frames import (
    IntoFrame,
    check_columns,
    check_nulls,
    check_time_zones,
    instants,
    normalise,
    time_zone,
    to_polars,
)

PRICE_COLUMNS = ("asset", "datetime", "price")


class PriceIndex:
    """Prices of each asset sorted by time, so that they are found with a binary search."""

    def __init__(self, market_prices: pl.DataFrame) -> None:
        # the sort is stable: the last of the prices with the same datetime is used
        df = market_prices.sort("datetime", maintain_order=True)
        self._prices: dict[str, tuple[list[int], list[float]]] = {}
        for part in df.partition_by("asset", maintain_order=True):
            self._prices[part["asset"][0]] = (instants(part["datetime"]), part["price"].to_list())

    def find(self, assets: Iterable[str], instant: int, exact: bool) -> dict[str, float]:
        """Prices of the assets at the given moment. Assets without a price are left out."""
        res = {}
        for asset in assets:
            times, prices = self._prices.get(asset, ((), ()))
            i = bisect_right(times, instant) - 1
            if i >= 0 and (not exact or times[i] == instant):
                res[asset] = prices[i]
        return res


def closest_market_price(
    asset: str | Sequence[str],
    datetime: datetime,
    market_prices: IntoFrame,
    *,
    exact: bool = False,
    substitute_datetime: bool = False,
) -> pl.DataFrame:
    """Find the last market price of some assets at a certain datetime.

    Args:
        asset: Name, or names, of the assets to look for.
        datetime: Datetime at which to look for the prices.
        market_prices: Data frame with columns `asset`, `datetime` and `price`.
        exact: If `True` only prices at the same datetime are used, otherwise the nearest before
            the datetime.
        substitute_datetime: If `True` the datetimes found are replaced by `datetime`.

    Returns:
        One row for each asset with a price, sorted by asset.
    """
    df = to_polars(market_prices, "market_prices")
    check_columns(df, PRICE_COLUMNS, "market_prices")
    df = normalise(df, "market_prices")
    at = pl.Series("datetime", [datetime]).dt.cast_time_unit("us")
    dtype = at.dtype
    assert isinstance(dtype, pl.Datetime)
    zone = time_zone(df)
    check_time_zones(zone, dtype.time_zone, "market_prices and the datetime argument")
    if zone is not None:
        at = at.dt.convert_time_zone(zone)
    moment = pl.lit(at.item(), dtype=df.schema["datetime"])

    assets = [asset] if isinstance(asset, str) else list(asset)
    found = pl.col("datetime") == moment if exact else pl.col("datetime") <= moment
    df = df.filter(pl.col("asset").is_in(assets) & found)
    check_nulls(df, PRICE_COLUMNS, "market_prices")
    df = (
        df.sort("datetime", maintain_order=True)
        .unique("asset", keep="last", maintain_order=True)
        .sort("asset")
    )
    return df.with_columns(moment.alias("datetime")) if substitute_datetime else df
