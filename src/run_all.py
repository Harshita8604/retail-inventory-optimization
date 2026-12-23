"""python src/run_all.py data/raw/online_retail_II.xlsx"""
import argparse
import json
import sqlite3
from pathlib import Path

import pandas as pd

import clean
import config as c
import dashboard
import forecast
import inventory

ROOT = Path(__file__).parent.parent


def main(raw, out, db, test_data=False):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    log = clean.run(raw, db)
    print(log.to_string(index=False))

    con = sqlite3.connect(db)
    demand, plan, accuracy, best = forecast.run(con)
    products = inventory.product_margins(con)
    plan = inventory.reorder_plan(plan, products)
    gaps = inventory.possible_stockouts(demand, products)
    products = products.merge(plan[["stock_code", "status"]], how="left", on="stock_code")
    products["status"] = products["status"].fillna("Not forecast")
    monthly = pd.read_sql("SELECT * FROM monthly_sales", con)
    stale = pd.read_sql("SELECT * FROM stale_products ORDER BY revenue DESC", con)
    weekly = pd.read_sql("SELECT * FROM weekly_demand", con)
    con.close()

    keep = ["stock_code", "description", "abc_class", "status", "simulated_stock", "forecast_units",
            "safety_stock", "reorder_point", "order_qty", "excess_units", "excess_value",
            "unit_cost", "used_fallback"]
    tables = {"cleaning_log": log, "dim_product": products, "fact_weekly_sales": weekly,
              "monthly_sales": monthly, "forecast_accuracy": accuracy, "inventory_plan": plan[keep],
              "possible_stockouts": gaps, "stale_products": stale}
    for name, df in tables.items():
        df.round(4).to_csv(out / f"{name}.csv", index=False)

    test = accuracy[(accuracy["stage"] == "test") & accuracy["chosen"]].iloc[0]
    summary = {
        "test_data": test_data, "weeks": demand.shape[1], "last_week": demand.columns[-1],
        "products": len(products), "products_forecast": len(plan),
        "revenue": products["revenue"].sum(), "returned": products["returned"].sum(),
        "below_median_price": products["below_median_price"].sum(),
        "possible_lost_revenue": gaps["est_lost_revenue"].sum(), "possible_stockouts": len(gaps),
        "method": best, "test_wape": test["wape"], "test_bias": test["bias"],
        "test_coverage": test["coverage"], "fallback_products": int(plan["used_fallback"].sum()),
        "sim_excess_value": plan["excess_value"].sum(),
        "sim_status": plan["status"].value_counts().to_dict(),
        "horizon": c.HORIZON, "lead_time": c.LEAD_TIME_WEEKS, "cost_ratio": c.UNIT_COST_RATIO,
    }
    summary = json.loads(json.dumps(summary, default=float))
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    dashboard.build(summary, tables, demand, out / "dashboard.html")
    print("\n" + accuracy.round(3).to_string(index=False))
    print("\n" + json.dumps(summary, indent=2))
    return summary, tables


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("raw")
    a.add_argument("--out", default=ROOT / "outputs")
    a.add_argument("--db", default=ROOT / "data/retail.db")
    a.add_argument("--test-data", action="store_true", help="mark the dashboard as made-up data")
    args = a.parse_args()
    main(args.raw, args.out, args.db, args.test_data)
