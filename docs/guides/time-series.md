# Disposition effect over time

With `time_series_de=True`, `portfolio_compute` also computes the disposition effect after each
transaction. It is available for the methods `"count"`, `"value"` and `"all"`.

```python
import disposition_effect as de

transactions = de.datasets.investor()
market_prices = de.datasets.marketprices()

result = de.portfolio_compute(transactions, market_prices, time_series_de=True)
print(result.timeseries)
```

For each transaction there are two values:

- `DEts`, the disposition effect of the gains and losses at that transaction only;
- `DETs`, the disposition effect of all the gains and losses up to that transaction.

Values are missing when there are no gains and losses to consider, such as at the first
transaction.

```python
print(de.disposition_summary_ts(result.timeseries))
```

## Single assets

The disposition effect may be present on some assets only. Use `assets_time_series_de` to follow
some of them over time.

```python
result = de.portfolio_compute(
    transactions,
    market_prices,
    time_series_de=True,
    assets_time_series_de=["ACO", "LSUG"],
)
print(result.timeseries.columns)
print(de.disposition_summary_ts(result.timeseries))
```

To plot the results, it is easier to have one row for each value.

```python
long = result.timeseries.unpivot(index=["investor", "datetime"], variable_name="series")
print(long.head())
```
