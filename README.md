# Retail Inventory Optimization & Demand Forecasting

**Business question:** what should a retailer reorder, how much, and where is it losing revenue?

**Tools:** Python, SQL (SQLite), pandas, scikit-learn, Power BI (DAX measures and build guide), pytest

![Dashboard](docs/dashboard.png)

## Main findings
From 1,067,371 raw rows covering December 2009 to December 2011, 1,000,685 sales lines remained after cleaning.

1. **A small part of the range earns most of the money.** 1,043 of 4,701 products (22%) bring in 80% of the £19.2M revenue.
2. **Sales peak in autumn.** September to November made 36% of 2010 revenue.
3. **Gaps in sales point to possible stockouts.** 750 gaps were found, worth about £473k if sales had continued at their previous rate.
4. **95 top-class (A) products have gone quiet.** They are listed in `outputs/stale_products.csv`.

### How good is the forecast?
Error on three later periods that were not used to choose the method. WAPE is total error as a share of total demand.

| Method | WAPE | Bias | Reorder point covered demand (target 95%) |
|---|---:|---:|---:|
| **Gradient boosting (chosen)** | **49.6%** | **-0.1%** | **85.7%** |
| 8-week moving average | 50.9% | -17.2% | 79.6% |
| Same weeks last year | 68.2% | +12.3% | 84.0% |

Gradient boosting is only slightly more accurate than the moving average. Its real gain is that it does not
under-forecast. Coverage misses the 95% target, so the safety stock formula is too low for this demand.

The interactive dashboard is `docs/index.html`, a copy of what the pipeline writes to `outputs/dashboard.html`. Download it and open it in any browser.

## Data
[Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) (UCI, CC BY 4.0):
about 1.07 million transaction lines from a UK online retailer, December 2009 to December 2011.
It has sales only. **There is no stock, cost or lead-time data.**

## Run it
```bash
pip install -r requirements.txt
python src/run_all.py data/raw/online_retail_II.xlsx   # writes outputs/
python -m pytest -q
```

## How it works
| Step | File | What it does |
|---|---|---|
| Clean | `src/clean.py` | Removes sheet overlap, duplicates, fees and voided orders, and logs every count |
| Analyse | `sql/views.sql` | ABC classes, monthly growth, returns, stale products (CTEs, window functions) |
| Forecast | `src/forecast.py` | Compares two simple methods with gradient boosting on demand over the next 4 weeks |
| Decide | `src/inventory.py` | Safety stock, reorder points, order quantities, margins, possible stockouts |
| Show | `src/dashboard.py`, `powerbi/` | Web dashboard, and a guide with DAX measures for Power BI |

- **Fair test:** the method is chosen on three earlier periods, and its error is reported on three later ones.
- **Reorder point** = forecast over lead time and review + z × weekly standard deviation × √weeks.
- **Coverage** is measured: how often that level would really have met demand, against the 95% target.

## Assumptions (all in `src/config.py`)
| Assumption | Value |
|---|---|
| Supplier lead time | 3 weeks for every product |
| Stock review | Weekly, with nothing already on order |
| Stock on hand | **Simulated**: random 0 to 20 weeks of recent demand, fixed seed |
| Unit cost | 55% of the product's median selling price |
| Service target | 95%, assuming normally distributed errors |
| Voided order | Same customer, product and quantity cancelled within 7 days |
| Exact duplicate lines | Treated as data errors and removed |
| ABC classes | A = first 80% of revenue, B = next 15%, C = the rest |

Stock status, order quantities, excess stock and margins depend on these. They show the method, not
facts about the retailer.

## Fallbacks
- **No sales a year ago:** the "same weeks last year" method uses the 8-week moving average for that product. It is flagged in `used_fallback`.
- **Too little history:** products sold in under 26 weeks, or not in the last 26, get no forecast and are marked "Not forecast".
- **Simple method wins:** if gradient boosting does not have the lowest error, the simpler method is used.
- **Bulk orders:** the top 0.5% of training targets are capped for gradient boosting only.

## Limits
- Sales are not the same as demand: a product that was out of stock looks like one nobody wanted.
- "Possible stockouts" are inferred from gaps in sales and cannot be confirmed.
- "Revenue below median price" includes normal bulk discounts, so it is not all avoidable loss.
