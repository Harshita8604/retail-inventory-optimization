"""Fill dashboard_template.html with the results. No external libraries."""
import json
from pathlib import Path

TOP_PRODUCTS = 300  # products whose weekly history is embedded


def build(summary, tables, demand, path):
    plan = tables["inventory_plan"].merge(
        tables["dim_product"][["stock_code", "revenue"]], on="stock_code").sort_values("revenue", ascending=False)
    top = plan["stock_code"].head(TOP_PRODUCTS)
    data = {
        "summary": summary,
        "monthly": json.loads(tables["monthly_sales"].to_json(orient="records")),
        "accuracy": json.loads(tables["forecast_accuracy"].to_json(orient="records")),
        "plan": json.loads(plan.drop(columns=["used_fallback", "unit_cost"]).round(1).to_json(orient="values")),
        "plan_cols": [x for x in plan.columns if x not in ("used_fallback", "unit_cost")],
        "gaps": json.loads(tables["possible_stockouts"].head(10).round(0).to_json(orient="records")),
        "weeks": list(demand.columns),
        "history": {k: json.loads(demand.loc[k].to_json(orient="values")) for k in top},
    }
    html = (Path(__file__).parent / "dashboard_template.html").read_text()
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    Path(path).write_text(html.replace("/*DATA*/null", payload))
