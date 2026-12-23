"""Made-up rows in the UCI file's format. For testing only, never for results."""
import sys

import numpy as np
import pandas as pd


def make(path, n_products=120, seed=0):
    rng = np.random.default_rng(seed)
    days = pd.date_range("2009-12-01", "2011-12-09")
    days = days[(days.dayofweek != 5) & ~((days.month == 12) & (days.day > 23))]
    rows, inv = [], 489434
    base = rng.lognormal(1.2, 0.8, n_products)
    price = rng.lognormal(0.8, 0.6, n_products).round(2) + 0.1
    for d in days:
        season = 1 + 0.8 * (d.month in (10, 11))
        for _ in range(12):
            inv += 1
            t = d + pd.Timedelta(minutes=int(rng.integers(480, 1000)))
            cust = np.nan if rng.random() < 0.2 else float(rng.integers(12346, 12900))
            for p in rng.choice(n_products, 6, replace=False):
                q = int(rng.poisson(base[p] * season)) + 1
                code = f"{20000 + p}" + ("a" if p % 10 == 0 else "")
                pr = price[p] if rng.random() < 0.8 else round(price[p] * 0.85, 2)
                rows.append((str(inv), code, f"TEST ITEM {p}", q, t, pr, cust, "United Kingdom"))
                if rng.random() < 0.02:
                    rows.append((f"C{inv}", code, f"TEST ITEM {p}", -q, t + pd.Timedelta(days=int(rng.choice([1, 20]))), pr, cust, "United Kingdom"))
            if rng.random() < 0.1:
                rows.append((str(inv), "POST", "POSTAGE", 1, t, 18.0, cust, "France"))
    df = pd.DataFrame(rows, columns=["Invoice", "StockCode", "Description", "Quantity",
                                     "InvoiceDate", "Price", "Customer ID", "Country"])
    df = df.sort_values("InvoiceDate")
    with pd.ExcelWriter(path) as x:  # the real sheets overlap in the same way
        df[df["InvoiceDate"] < "2010-12-10"].to_excel(x, sheet_name="Year 2009-2010", index=False)
        df[df["InvoiceDate"] >= "2010-12-01"].to_excel(x, sheet_name="Year 2010-2011", index=False)


if __name__ == "__main__":
    make(sys.argv[1])
