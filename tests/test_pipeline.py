import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import clean, config as c, forecast, inventory, make_test_data, run_all  # noqa: E401,E402

COLS = ["invoice", "stock_code", "description", "quantity", "invoice_date", "price", "customer_id", "country"]


def frame(rows):
    df = pd.DataFrame(rows, columns=COLS)
    df["invoice_date"] = pd.to_datetime(df["invoice_date"], format="mixed")
    return df


def test_cleaning_rules():
    a = frame([
        ("1", "10001a", "X", 5, "2010-01-04", 2.0, 1.0, "UK"),
        ("1", "10001a", "X", 5, "2010-01-04", 2.0, 1.0, "UK"),        # exact duplicate
        ("2", "POST", "POSTAGE", 1, "2010-01-04", 9.0, 1.0, "UK"),    # not a product
        ("3", "10002", "Y", 900, "2010-01-05", 1.0, 2.0, "UK"),       # voided by C4
        ("C4", "10002", "Y", -900, "2010-01-05 01:00", 1.0, 2.0, "UK"),
        ("5", "10002", "Y", 7, "2010-01-06", 1.0, 2.0, "UK"),
        ("C6", "10002", "Y", -7, "2010-02-06", 1.0, 2.0, "UK"),       # late: a real return
        ("7", "10003", None, -4, "2010-01-06", 0.0, np.nan, "UK"),    # write-off
    ])
    b = frame([("5", "10002", "Y", 7, "2010-01-06", 1.0, 2.0, "UK"),  # sheet overlap
               ("8", "10001A", "X", 1, "2010-03-06", 2.0, np.nan, "UK")])
    sales, returns, log = clean.clean([a, b])
    assert sorted(sales["invoice"]) == ["1", "5", "8"]
    assert list(returns["invoice"]) == ["C6"]
    assert set(sales["stock_code"]) == {"10001A", "10002"}
    n = log.set_index("step")["rows"]
    removed = n[n.index.str.startswith("removed")].sum()
    assert n["raw rows"] == removed + len(sales) + len(returns)


def test_one_cancellation_voids_one_sale():
    s = frame([("1", "10001", "X", 5, "2010-01-04", 2.0, 1.0, "UK"), ("2", "10001", "X", 5, "2010-01-05", 2.0, 1.0, "UK")])
    k = frame([("C3", "10001", "X", -5, "2010-01-06", 2.0, 1.0, "UK")])
    sale_ids, _ = clean.find_voided(s, k)
    assert list(sale_ids) == [1]


def test_forecasts_do_not_see_the_future():
    rng = np.random.default_rng(1)
    D = rng.poisson(20, (40, 100)).astype(float)
    dates = list(pd.date_range("2010-01-04", periods=100, freq="7D"))
    changed = D.copy()
    changed[:, 91:] = 1e6
    p1, _ = forecast.predict(D, dates, 90)
    p2, _ = forecast.predict(changed, dates, 90)
    for m in p1:
        np.testing.assert_allclose(p1[m], p2[m])


def test_safety_stock_covers_target_on_normal_demand():
    D = np.random.default_rng(2).normal(100, 10, (5000, c.RECENT_WEEKS + c.HORIZON))
    t = c.RECENT_WEEKS - 1
    level = c.HORIZON * 100 + forecast.safety_stock(D, t)
    assert (D[:, t + 1:].sum(1) <= level).mean() == pytest.approx(0.95, abs=0.015)


def test_stockout_gap_found_and_unfinished_gap_ignored():
    weeks = [str(d.date()) for d in pd.date_range("2010-01-04", periods=14, freq="7D")]
    d = pd.DataFrame([[10] * 8 + [0] * 3 + [10] * 3, [10] * 12 + [0] * 2], index=["1", "2"], columns=weeks, dtype=float)
    info = pd.DataFrame({"stock_code": ["1", "2"], "description": "", "abc_class": "A", "median_price": 2.0})
    g = inventory.possible_stockouts(d, info)
    assert g[["stock_code", "weeks_out", "est_lost_revenue"]].values.tolist() == [["1", 3, 60.0]]


def test_full_run(tmp_path):
    make_test_data.make(tmp_path / "t.xlsx")
    s, tables = run_all.main(tmp_path / "t.xlsx", tmp_path / "out", tmp_path / "t.db", test_data=True)
    plan = tables["inventory_plan"]
    assert len(plan) > 50 and not plan.isna().any().any()
    assert (plan["order_qty"] >= 0).all()
    assert not ((plan["order_qty"] > 0) & (plan["excess_units"] > 0)).any()
    con = sqlite3.connect(tmp_path / "t.db")
    raw = con.execute("SELECT SUM(revenue) FROM sales").fetchone()[0]
    assert raw == pytest.approx(s["revenue"])
    assert tables["dim_product"]["revenue_share"].sum() == pytest.approx(1)
    assert "/*DATA*/null" not in (tmp_path / "out/dashboard.html").read_text()
