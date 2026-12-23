"""Reorder plan, margins and possible past stockouts."""
import numpy as np
import pandas as pd

import config as c


def reorder_plan(plan, products):
    """Stock is SIMULATED (see config). Nothing is assumed to be already on order."""
    p = plan.merge(products, on="stock_code")
    cover = np.random.default_rng(c.RANDOM_SEED).uniform(*c.STOCK_COVER_WEEKS, len(p))
    p["simulated_stock"] = (cover * p["recent_weekly_units"]).round()
    p["reorder_point"] = np.ceil(p["forecast_units"] + p["safety_stock"])
    p["order_qty"] = (p["reorder_point"] - p["simulated_stock"]).clip(lower=0)
    weekly = p["forecast_units"] / c.HORIZON
    ceiling = np.maximum(p["reorder_point"], weekly * c.OVERSTOCK_COVER_WEEKS)
    p["excess_units"] = (p["simulated_stock"] - ceiling).clip(lower=0).round()
    p["excess_value"] = p["excess_units"] * p["unit_cost"]
    p["status"] = np.select(
        [p["simulated_stock"] < p["forecast_units"], p["order_qty"] > 0, p["excess_units"] > 0],
        ["Stockout risk", "Reorder", "Overstock"], "Healthy")
    return p


def product_margins(con):
    """Margin uses an ASSUMED unit cost, so only comparisons between products mean anything."""
    s = pd.read_sql("SELECT stock_code, quantity, price, revenue FROM sales", con)
    r = pd.read_sql("SELECT stock_code, -SUM(quantity) AS returned_units, -SUM(revenue) AS returned "
                    "FROM returns GROUP BY 1", con)
    s["median_price"] = s.groupby("stock_code")["price"].transform("median")
    s["below_median"] = (s["median_price"] - s["price"]).clip(lower=0) * s["quantity"]
    m = s.groupby("stock_code").agg(median_price=("median_price", "first"),
                                    below_median_price=("below_median", "sum")).reset_index()
    p = pd.read_sql("SELECT * FROM product_abc", con).merge(m).merge(r, how="left", on="stock_code")
    p[["returned_units", "returned"]] = p[["returned_units", "returned"]].fillna(0)
    p["unit_cost"] = c.UNIT_COST_RATIO * p["median_price"]
    net = p["revenue"] - p["returned"]
    p["est_margin"] = net - p["unit_cost"] * (p["units"] - p["returned_units"])
    p["est_margin_pct"] = (p["est_margin"] / net).where(net > 0)
    p["return_rate"] = p["returned"] / p["revenue"]
    return p


def possible_stockouts(demand, products):
    """Steady sellers that stopped for 2+ weeks and then resumed.

    This is a signal, not proof: the data has no stock levels. Weeks when the whole
    shop was closed do not count. Lost revenue assumes the prior 8-week average.
    """
    open_weeks = demand.columns[demand.sum() > 0]
    d, rows = demand[open_weeks], []
    info = products[products["abc_class"] != "C"].set_index("stock_code")
    for code in info.index.intersection(d.index):
        x, t = d.loc[code].to_numpy(), 8
        while t < len(x):
            if x[t] == 0 and (x[t - 8:t] > 0).all():
                end = t
                while end < len(x) and x[end] == 0:
                    end += 1
                if end - t >= 2 and end < len(x):
                    lost = (end - t) * x[t - 8:t].mean()
                    rows.append((code, info.at[code, "description"], open_weeks[t], end - t,
                                 lost, lost * info.at[code, "median_price"]))
                t = end
            t += 1
    cols = ["stock_code", "description", "first_week", "weeks_out", "est_lost_units", "est_lost_revenue"]
    return pd.DataFrame(rows, columns=cols).sort_values("est_lost_revenue", ascending=False)
