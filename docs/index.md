# dispositionEffect

![dispositionEffect logo](images/logo.png){ align=right width=180 }

Evaluate the presence of the disposition effect in the behaviour of an investor, based only on
their transactions and on the market prices of the traded assets.

The disposition effect is the tendency of investors to sell assets that have gained value and to
keep those that have lost value (Shefrin and Statman, 1985).

This is the Python version of the R package
[dispositionEffect](https://marcozanotti.github.io/dispositionEffect/). It is a native
implementation built on [Polars](https://pola.rs), and it is tested against the results of the R
package.

## Installation

Install the released version from [PyPI](https://pypi.org/project/dispositionEffect/):

```bash
pip install dispositionEffect

# to also use pandas data frames as input
pip install "dispositionEffect[pandas]"
```

Or the development version from GitHub:

```bash
pip install "git+https://github.com/marcozanotti/disposition-effect-py"
```

It requires Python 3.11 or later.

## Quick start

```python
import dispositionEffect as de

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
| [`portfolio_compute`][dispositionEffect.portfolio_compute] | Gains and losses of an investor, from transactions and market prices |
| [`disposition_compute`][dispositionEffect.disposition_compute] | Disposition effect of each asset, or of the investor |
| [`disposition_summary`][dispositionEffect.disposition_summary] | Summary statistics |
| [`disposition_effect`][dispositionEffect.disposition_effect], [`disposition_difference`][dispositionEffect.disposition_difference] | The formulas, on numbers or series |
| [`gains_losses`][dispositionEffect.gains_losses] | Gains and losses at a single transaction, for advanced uses |

The [reference](reference.md) describes all the functions and the datasets.

## Guides

- [Getting started](guides/getting-started.md)
- [Analysis of the disposition effect](guides/analysis.md), also for
  [several investors in parallel](guides/analysis.md#in-parallel)
- [Disposition effect over time](guides/time-series.md)

Coming from R? See the
[differences from the R package](https://github.com/marcozanotti/disposition-effect-py#differences-from-the-r-package).

## References

- Ballestra, L. V., Guizzardi, A., Mazzucchelli, L. (2024). [Integrating narrow and wide framing
  disposition effect: A novel approach incorporating perceived risk and realized asset
  performance](https://doi.org/10.1016/j.jebo.2024.02.028). *Journal of Economic Behavior &
  Organization*, 220, 422-432
- Mazzucchelli, L., Zanotti, M., et al. (2026). [Do Short Exposure and Systematic Risk Exposure
  Drive Asymmetries in the Disposition Effect?](https://arxiv.org/abs/2605.00016) arXiv

## Getting help

If you find a bug, please open an
[issue on GitHub](https://github.com/marcozanotti/disposition-effect-py/issues) with a minimal
reproducible example.

## Developers and licence

Developed by Lorenzo Mazzucchelli and Marco Zanotti, and released under the
[MIT licence](https://github.com/marcozanotti/disposition-effect-py/blob/main/LICENSE).

Thanks to [Claud Graphics](https://www.behance.net/claudiocec3c4f) for the logo.
