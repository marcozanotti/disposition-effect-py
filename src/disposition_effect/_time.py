"""Durations in market hours."""

from __future__ import annotations

import re
import warnings
from datetime import datetime

_SECOND = 1_000_000
_DAY = 86_400 * _SECOND
_UNITS = {"secs": 1, "mins": 60, "hours": 3_600, "days": 86_400, "weeks": 604_800}
_THRESHOLD = re.compile(r"\s*(\d+(?:\.\d+)?)\s+(sec|min|hour|day|week)s?\s*")


def _weekdays_before(day: int) -> int:
    """Number of weekdays from Monday 1969-12-29 up to the day before ``day``."""
    weeks, rest = divmod(day + 3, 7)
    return 5 * weeks + min(rest, 5)


def market_seconds(start: int, end: int, pre_market: float = 8, after_market: float = 22) -> float:
    """Market seconds between two wall-clock times, in microseconds since the epoch."""
    start_day, start_time = divmod(start, _DAY)
    end_day, end_time = divmod(end, _DAY)
    # 1970-01-01 was a Thursday, so that 0 is Monday, 5 Saturday and 6 Sunday
    if (start_day + 3) % 7 > 4:
        warnings.warn("The start datetime is not on a valid trading day.", stacklevel=3)
    if (end_day + 3) % 7 > 4:
        warnings.warn("The end datetime is not on a valid trading day.", stacklevel=3)
    if end_day < start_day:
        raise ValueError("The end datetime must not be on an earlier date than the start datetime.")

    market_open, market_close = pre_market * 3_600, after_market * 3_600
    start_secs = min(start_time / _SECOND, market_close)
    end_secs = max(end_time / _SECOND, market_open)
    if start_day == end_day:
        return end_secs - start_secs
    full_days = _weekdays_before(end_day + 1) - _weekdays_before(start_day) - 2
    if full_days < 0:  # weekend days only, or a single working day
        return 0.0
    return (
        full_days * (market_close - market_open)
        + (market_close - start_secs)
        + (end_secs - market_open)
    )


def _to_wall_clock(x: datetime) -> int:
    delta = x.replace(tzinfo=None) - datetime(1970, 1, 1)
    return (delta.days * 86_400 + delta.seconds) * _SECOND + delta.microseconds


def wall_clock_pair(start: datetime, end: datetime) -> tuple[int, int]:
    """Wall-clock times of two datetimes, both in the time zone of ``end``."""
    if (start.tzinfo is None) != (end.tzinfo is None):
        raise ValueError("Datetimes must either all have a time zone or all have none.")
    if end.tzinfo is not None:
        start = start.astimezone(end.tzinfo)
    return _to_wall_clock(start), _to_wall_clock(end)


def difftime_financial(
    start: datetime,
    end: datetime,
    *,
    pre_market: float = 8,
    after_market: float = 22,
    units: str = "hours",
) -> float:
    """Time between two datetimes, counting market hours of working days only.

    Args:
        start: Initial datetime.
        end: Final datetime. Market hours are expressed in its time zone; datetimes without a
            time zone are read as local market time.
        pre_market: Hour of the day at which the pre-market begins.
        after_market: Hour of the day at which the after-market ends.
        units: One of `"secs"`, `"mins"`, `"hours"`, `"days"` and `"weeks"`. A day is 24 market
            hours, not a trading day.

    Returns:
        The duration in the given units.

    Raises:
        ValueError: If `end` is on an earlier date than `start`.
    """
    if units not in _UNITS:
        raise ValueError(f"units must be one of {list(_UNITS)}, not {units!r}.")
    first, last = wall_clock_pair(start, end)
    return market_seconds(first, last, pre_market, after_market) / _UNITS[units]


def parse_threshold(time_threshold: str) -> float:
    """Convert a threshold such as ``"5 mins"`` to seconds."""
    match = _THRESHOLD.fullmatch(time_threshold)
    if match is None:
        raise ValueError(
            f"Invalid time_threshold {time_threshold!r}: it must be a number, a space and one of "
            "'secs', 'mins', 'hours', 'days' and 'weeks', for instance '5 mins'."
        )
    return float(match[1]) * _UNITS[match[2] + "s"]


def threshold_met(start: int, end: int, threshold: float) -> bool:
    return threshold == 0 or market_seconds(start, end) >= threshold
