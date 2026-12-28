# Analysis of the disposition effect

This guide uses the real transactions of 10 investors on 337 assets, from 2010 to 2018.

```python
import polars as pl

import disposition_effect as de

data = de.datasets.de_analysis()
print(data.transactions.group_by("investor").len().sort("investor"))
```

## A single investor

```python
transactions = data.transactions.filter(investor="QZ621")

result = de.portfolio_compute(transactions, data.marketprices)
print(result.portfolio.head())
print(de.disposition_summary(result.portfolio))
```

### Method

`method` sets how gains and losses are measured:

- `"count"`: number of gains and losses;
- `"total"`: traded or held quantities;
- `"value"`: returns, averaged over the number of transactions of the asset;
- `"duration"`: hours for which gains and losses were held, counting market hours only;
- `"all"`: all of them;
- `"none"`: only the final portfolio is computed.

```python
result = de.portfolio_compute(transactions, data.marketprices, method="all")
print(de.disposition_compute(result.portfolio, aggregate_fun="mean"))
```

For durations a ratio is not meaningful, so the disposition difference, `RG - |RL|`, is used: its
column is named `DD_duration`. With `dispdiff_value=True` it is also used for `"value"`.

### Short selling

With `allow_short=False`, short positions have no gains and losses.

### Time threshold

When transactions are very close in time, the behaviour of the investor is not expected to change.
With `time_threshold`, paper gains and losses are computed only if enough time has passed from the
previous transaction. Realized ones are always computed.

```python
result = de.portfolio_compute(transactions, data.marketprices, time_threshold="60 mins")
```

The time is measured in market hours, from 8 to 22 on working days. A threshold of `"1 days"` is
therefore 24 market hours, which is more than one trading day.

### Market prices

By default, market prices must be available at the datetime of each transaction. A warning is given
for each missing price, and the asset is left out of the computations at that transaction. With
`exact_market_prices=False` the last price before the transaction is used instead: when
transactions are rare, it may be out of date.

### Portfolio driven disposition effect

With `portfolio_driven_de=True`, gains and losses are computed separately for the transactions made
when the whole portfolio was gaining and when it was losing value. The two groups are in the column
`type`, and must be analysed separately.

```python
result = de.portfolio_compute(transactions, data.marketprices, portfolio_driven_de=True)
for (group,), portfolio in result.portfolio.partition_by("type", as_dict=True).items():
    print(group, de.disposition_compute(portfolio, aggregate_fun="mean"))
```

## Several investors

`portfolio_compute` works on one investor at a time.

```python
effects = pl.concat(
    de.disposition_compute(
        de.portfolio_compute(trx, data.marketprices).portfolio, aggregate_fun="mean"
    )
    for trx in data.transactions.partition_by("investor", maintain_order=True)
)
print(effects.sort("DE_count", descending=True))
```

### In parallel

With many investors, the work can be split among processes. Polars must not be used in forked
processes, so choose the `spawn` start method. The market prices are sent to each process once,
through the initializer.

```python
# save as a script
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import polars as pl

import disposition_effect as de

prices = None


def set_prices(market_prices):
    global prices
    prices = market_prices


def investor_effect(transactions):
    result = de.portfolio_compute(transactions, prices)
    return de.disposition_compute(result.portfolio, aggregate_fun="mean")


if __name__ == "__main__":
    data = de.datasets.de_analysis()
    investors = data.transactions.partition_by("investor", maintain_order=True)
    with ProcessPoolExecutor(
        max_workers=4,
        mp_context=get_context("spawn"),
        initializer=set_prices,
        initargs=(data.marketprices,),
    ) as pool:
        effects = pl.concat(pool.map(investor_effect, investors))
    print(effects)
```

Starting the processes takes time. For a few investors, such as those of this example, the simple
loop is faster.
