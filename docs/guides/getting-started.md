# Getting started

The disposition effect is the tendency of investors to sell assets that have gained value and to
keep those that have lost value. It was first described by Shefrin and Statman (1985), and it has
since been found in retail and professional investors alike.

## Data

Two data frames are needed, in either Polars or pandas.

**Transactions**, with one row for each operation of the investor: the `investor`, the `type`
(`"B"` for buys and `"S"` for sells), the `asset`, the `quantity`, the `price` and the `datetime`.
Quantities are positive for sells too, and rows must be sorted by time.

```python
import disposition_effect as de

transactions = de.datasets.investor()
print(transactions.head())
```

**Market prices**, with the `price` of each traded `asset` at the `datetime` of each transaction.

```python
market_prices = de.datasets.marketprices()
print(market_prices.head())
```

## Gains and losses

At each transaction, the investor's gains and losses are of two kinds:

- **realized** gains (RG) and losses (RL), when a position is closed, even in part;
- **paper** gains (PG) and losses (PL), for all the positions that stay open, including what is
  left of a position closed in part.

`portfolio_compute` computes them along all the transactions, and also returns the final portfolio.

```python
result = de.portfolio_compute(transactions, market_prices, method="count")
print(result.portfolio)
```

## Disposition effect

The disposition effect is

$$DE = \frac{RG}{RG + PG} - \frac{RL}{RL + PL}$$

It goes from -1 to 1. Positive values show the disposition effect, negative values the opposite
behaviour, and zero that there is no effect.

```python
# for each asset
print(de.disposition_compute(result.portfolio))

# for the investor, as the mean of the assets
print(de.disposition_compute(result.portfolio, aggregate_fun="mean"))

# summary statistics
print(de.disposition_summary(result.portfolio))
```

The formula is also available on its own, for numbers and for series.

```python
print(de.disposition_effect(realized_gains=3, paper_gains=1, realized_losses=1, paper_losses=3))
```
