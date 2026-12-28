# disposition-effect <a href="https://marcozanotti.github.io/disposition-effect-py/"><img src="docs/images/logo.png" align="right" width="160" alt="disposition-effect logo"></a>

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
print(de.disposition_summary(result.portfolio))
```

Inputs can be Polars or pandas data frames. Results are always Polars data frames: use
`.to_pandas()` to convert them.

## Main functions

| Function | Use |
|---|---|
| `portfolio_compute` | Gains and losses of an investor, from transactions and market prices |
| `disposition_compute` | Disposition effect of each asset, or of the investor |
| `disposition_summary`, `disposition_summary_ts` | Summary statistics |
| `disposition_effect`, `disposition_difference` | The formulas, on numbers or series |
| `gains_losses` | Gains and losses at a single transaction, for advanced uses |

The [website](https://marcozanotti.github.io/disposition-effect-py/) has the reference of all the functions and the guides:
[getting started](https://marcozanotti.github.io/disposition-effect-py/guides/getting-started/),
[analysis of the disposition effect](https://marcozanotti.github.io/disposition-effect-py/guides/analysis/) and
[disposition effect over time](https://marcozanotti.github.io/disposition-effect-py/guides/time-series/).

## Differences from the R package

The functions, their arguments and the names of the columns are the same, and so are the results.
What changes:

- **Return value.** `portfolio_compute` always returns an object with two attributes, `portfolio`
  and `timeseries`. In R it returns a data frame, or a list with `time_series_DE = TRUE`.
- **Arguments.** Names are in lower case (`time_series_de`), and optional arguments must be
  given by name. In `difftime_financial`, `from` and `to` are called `start` and `end`.
- **One investor at a time.** Transactions of more than one investor raise an error, while R
  assigns all of them to the first investor.
- **Time zones.** Datetimes without a time zone are read as local market time. Transactions and
  market prices must either both have a time zone or both have none.
- **Missing values.** They are not allowed in the transactions, nor in the prices of the traded
  assets. In the summaries they are always ignored, and statistics without any observation are
  missing instead of infinite.
- **Missing market prices.** `gains_losses` leaves out the assets without a market price.
- **Not included.** The arguments `verbose` and `progress`, `price_only` of
  `closest_market_price`, and the pipe operator.

## Development

```bash
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run --group docs zensical serve
```

The reference results in `tests/reference` come from the R package. `manifest.json` records its
version and commit. To export them again:

```bash
Rscript tools/export_reference.R <R package folder> tests/reference <temporary folder>
uv run python tools/build_datasets.py <temporary folder>
```

## References

- Mazzucchelli, 2022, *An Analysis of Short Selling and Volatility Impact on the Disposition
  Effect* (working paper)
- Filippin, Mazzucchelli, and Zanotti, 2022, *Portfolio driven disposition effect: the wide
  framing approach* (working paper)
- Mazzucchelli, and Zanotti, 2022, *Mean reverting expectations to rationalize the disposition
  effect* (working paper)

## Licence

MIT
