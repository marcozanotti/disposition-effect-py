"""Analysis of the disposition effect on financial portfolios."""

from importlib.metadata import version

from . import datasets
from ._disposition import (
    disposition_compute,
    disposition_compute_ts,
    disposition_difference,
    disposition_effect,
    disposition_summary,
    disposition_summary_ts,
)
from ._gains import (
    gains_losses,
    paper_compute,
    paper_count,
    paper_duration,
    paper_total,
    paper_value,
    realized_compute,
    realized_count,
    realized_duration,
    realized_empty,
    realized_total,
    realized_value,
)
from ._portfolio import PortfolioResult, evaluate_portfolio, portfolio_compute
from ._prices import closest_market_price
from ._time import difftime_financial

__version__ = version("disposition-effect")

__all__ = [
    "PortfolioResult",
    "closest_market_price",
    "datasets",
    "difftime_financial",
    "disposition_compute",
    "disposition_compute_ts",
    "disposition_difference",
    "disposition_effect",
    "disposition_summary",
    "disposition_summary_ts",
    "evaluate_portfolio",
    "gains_losses",
    "paper_compute",
    "paper_count",
    "paper_duration",
    "paper_total",
    "paper_value",
    "portfolio_compute",
    "realized_compute",
    "realized_count",
    "realized_duration",
    "realized_empty",
    "realized_total",
    "realized_value",
]
