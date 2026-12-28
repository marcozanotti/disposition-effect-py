# disposition-effect

![disposition-effect logo](images/logo.png){ align=right width=180 }

Evaluate the presence of the disposition effect in the behaviour of an investor, based only on
their transactions and on the market prices of the traded assets.

The disposition effect is the tendency of investors to sell assets that have gained value and to
keep those that have lost value (Shefrin and Statman, 1985).

This is the Python version of the R package
[dispositionEffect](https://marcozanotti.github.io/dispositionEffect/). It is a native
implementation built on [Polars](https://pola.rs), and it is tested against the results of the R
package.

## Installation

The package is not on PyPI yet. Install it from GitHub:

```bash
pip install "git+https://github.com/marcozanotti/disposition-effect-py"

# to also use pandas data frames as input
pip install "disposition-effect[pandas] @ git+https://github.com/marcozanotti/disposition-effect-py"
```

It requires Python 3.11 or later.

## Quick start

```python
import disposition_effect as de

transactions = de.datasets.investor()
market_prices = de.datasets.marketprices()

# realized and paper gains and losses of each asset
result = de.portfolio_compute(transactions, market_prices, method="count")
print(result.portfolio)

# disposition effect of each asset, and of the investor
print(de.disposition_compute(result.portfolio))
print(de.disposition_compute(result.portfolio, aggregate_fun="mean"))
```

Inputs can be Polars or pandas data frames. Results are always Polars data frames: use
`.to_pandas()` to convert them.

## Overview

| Function | Use |
|---|---|
| [`portfolio_compute`][disposition_effect.portfolio_compute] | Gains and losses of an investor, from transactions and market prices |
| [`disposition_compute`][disposition_effect.disposition_compute] | Disposition effect of each asset, or of the investor |
| [`disposition_summary`][disposition_effect.disposition_summary] | Summary statistics |
| [`disposition_effect`][disposition_effect.disposition_effect], [`disposition_difference`][disposition_effect.disposition_difference] | The formulas, on numbers or series |
| [`gains_losses`][disposition_effect.gains_losses] | Gains and losses at a single transaction, for advanced uses |

The [reference](reference.md) describes all the functions and the datasets.

## Guides

- [Getting started](guides/getting-started.md)
- [Analysis of the disposition effect](guides/analysis.md), also for
  [several investors in parallel](guides/analysis.md#in-parallel)
- [Disposition effect over time](guides/time-series.md)

Coming from R? See the
[differences from the R package](https://github.com/marcozanotti/disposition-effect-py#differences-from-the-r-package).

## References

- Mazzucchelli, 2022, *An Analysis of Short Selling and Volatility Impact on the Disposition
  Effect* (working paper)
- Filippin, Mazzucchelli, and Zanotti, 2022, *Portfolio driven disposition effect: the wide
  framing approach* (working paper)
- Mazzucchelli, and Zanotti, 2022, *Mean reverting expectations to rationalize the disposition
  effect* (working paper)

## Citation

To cite the package in publications, use:

> Mazzucchelli L., Zanotti M. (2026). *disposition-effect: Analysis of the disposition effect on
> financial portfolios*. Python package version 0.1.0.
> <https://github.com/marcozanotti/disposition-effect-py>

## Getting help

If you find a bug, please open an
[issue on GitHub](https://github.com/marcozanotti/disposition-effect-py/issues) with a minimal
reproducible example.

## Developers and licence

Developed by Lorenzo Mazzucchelli and Marco Zanotti, and released under the
[MIT licence](https://github.com/marcozanotti/disposition-effect-py/blob/main/LICENSE).

Thanks to [Claud Graphics](https://www.behance.net/claudiocec3c4f) for the logo.
