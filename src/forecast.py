"""Forecast total demand over the next HORIZON weeks, per product.

Three methods are compared on past data. The method is chosen on earlier folds
and its accuracy is reported on later folds that played no part in the choice.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

import config as c


def demand_matrix(con):
    """Products x full weeks. 0 = no sale that week, NaN = before the first sale."""
    weeks = pd.read_sql("SELECT week FROM weeks ORDER BY week", con)["week"]
    long = pd.read_sql("SELECT stock_code, week, units FROM weekly_demand", con)
    d = long.pivot(index="stock_code", columns="week", values="units").reindex(columns=weeks)
    launched = d.notna().cummax(axis=1)
    return d.fillna(0).where(launched).astype(float)


def eligible(D, t):
    """Uses only weeks up to t: enough history, and sold recently."""
    past = D[:, :t + 1]
    return ((past > 0).sum(1) >= c.MIN_ACTIVE_WEEKS) & ((past[:, -c.RECENT_WEEKS:] > 0).any(1))


def _mean(D, a, b):
    """Mean of weeks a..b-1; NaN if any week is missing."""
    return D[:, a:b].mean(1) if a >= 0 else np.full(len(D), np.nan)


def features(D, dates, t):
    """Feature table at origin t (last known week). Never reads past week t."""
    H = c.HORIZON
    level = np.nanmean(D[:, max(0, t + 1 - c.RECENT_WEEKS):t + 1], axis=1)
    last_year = _mean(D, t + 1 - 52, t + 1 + H - 52)
    X = {f"mean_{w}": _mean(D, t + 1 - w, t + 1) / level for w in (1, 2, 4, 8, 13)}
    X["last_year_next"] = last_year / level
    X["yoy"] = _mean(D, t - 7, t + 1) / np.maximum(_mean(D, t - 59, t - 51), 0.1)
    X["zero_share"] = (D[:, max(0, t + 1 - c.RECENT_WEEKS):t + 1] == 0).mean(1)
    X["log_level"] = np.log1p(level)
    X["week_of_year"] = np.full(len(D), dates[t].isocalendar()[1])
    return pd.DataFrame(X), level


def baseline_forecasts(D, t):
    H = c.HORIZON
    ma = H * np.nanmean(D[:, t - 7:t + 1], axis=1)
    last_year = H * _mean(D, t + 1 - 52, t + 1 + H - 52)
    growth = np.clip(_mean(D, t - 7, t + 1) / np.maximum(_mean(D, t - 59, t - 51), 0.1), 0.5, 2)
    sn = last_year * growth
    no_history = np.isnan(sn)
    return ma, np.where(no_history, ma, sn), no_history  # FALLBACK: moving average


def boosting_forecast(D, dates, t):
    """One model for all products, trained only on origins whose outcome is known at t."""
    H, Xs, ys, ws = c.HORIZON, [], [], []
    for s in range(c.RECENT_WEEKS, t - H + 1):
        keep = eligible(D, s)
        if not keep.any():
            continue
        X, level = features(D[keep], dates, s)
        Xs.append(X)
        ys.append(D[keep, s + 1:s + 1 + H].mean(1) / level)
        ws.append(level)
    y, w = np.concatenate(ys), np.concatenate(ws)
    y = np.minimum(y, np.quantile(y, 0.995))  # limit the pull of one-off bulk orders
    model = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, min_samples_leaf=100,
                                          l2_regularization=1.0, random_state=c.RANDOM_SEED)
    model.fit(pd.concat(Xs), y, sample_weight=w)
    X, level = features(D[eligible(D, t)], dates, t)
    return np.maximum(model.predict(X), 0) * level * H


def predict(D, dates, t):
    """Train on every product eligible at the time; predict those eligible at t."""
    ma, sn, fallback = baseline_forecasts(D[eligible(D, t)], t)
    return {"moving_average": ma, "seasonal_naive": sn,
            "gradient_boosting": boosting_forecast(D, dates, t)}, fallback


def safety_stock(D, t):
    """z x weekly demand standard deviation x sqrt(weeks covered)."""
    sd = np.nanstd(D[:, t + 1 - c.RECENT_WEEKS:t + 1], axis=1, ddof=1)
    return c.SERVICE_Z * sd * np.sqrt(c.HORIZON)


def backtest(D, dates):
    n, rows = D.shape[1], []
    folds = c.SELECT_FOLDS + c.TEST_FOLDS
    first_origin = n - 1 - c.HORIZON * folds
    if first_origin < 60:
        raise ValueError(f"Need more history: {n} full weeks is too short for {folds} folds")
    for k in range(folds, 0, -1):
        t = n - 1 - c.HORIZON * k
        d = D[eligible(D, t)]
        actual = d[:, t + 1:t + 1 + c.HORIZON].sum(1)
        preds, _ = predict(D, dates, t)
        ss = safety_stock(d, t)
        for m, p in preds.items():
            rows.append(pd.DataFrame({
                "stage": "select" if k > c.TEST_FOLDS else "test", "origin": dates[t], "method": m,
                "actual": actual, "forecast": p, "covered": actual <= p + ss}))
    return pd.concat(rows, ignore_index=True)


def summarise(bt):
    g = bt.assign(abs_err=(bt["actual"] - bt["forecast"]).abs()).groupby(["stage", "method"])
    s = g.agg(actual=("actual", "sum"), forecast=("forecast", "sum"), abs_err=("abs_err", "sum"),
              coverage=("covered", "mean"), n=("actual", "size")).reset_index()
    s["wape"] = s["abs_err"] / s["actual"]             # weighted absolute percentage error
    s["bias"] = s["forecast"] / s["actual"] - 1        # + means over-forecast
    return s[["stage", "method", "wape", "bias", "coverage", "n"]]


def run(con):
    demand = demand_matrix(con)
    D, dates = demand.to_numpy(), [pd.Timestamp(w) for w in demand.columns]
    accuracy = summarise(backtest(D, dates))
    best = accuracy[accuracy["stage"] == "select"].sort_values("wape")["method"].iloc[0]
    accuracy["chosen"] = accuracy["method"] == best

    t = D.shape[1] - 1
    keep = eligible(D, t)
    preds, fb = predict(D, dates, t)
    plan = pd.DataFrame({
        "stock_code": demand.index[keep],
        "forecast_units": preds[best],
        "recent_weekly_units": np.nanmean(D[keep][:, -c.RECENT_WEEKS:], axis=1),
        "safety_stock": safety_stock(D[keep], t),
        "used_fallback": fb if best == "seasonal_naive" else False,
    })
    return demand, plan, accuracy, best
