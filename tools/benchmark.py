"""Time portfolio_compute on the 10 investors of the bundled real dataset."""

import time

import disposition_effect as de

data = de.datasets.de_analysis()
investors = data.transactions.partition_by("investor", maintain_order=True)
for method in ("count", "all"):
    times = []
    for _ in range(5):
        start = time.perf_counter()
        for trx in investors:
            de.portfolio_compute(trx, data.marketprices, method=method, exact_market_prices=False)
        times.append(time.perf_counter() - start)
    print(f"{method}: median {sorted(times)[2]:.2f} s, slowest {max(times):.2f} s")
