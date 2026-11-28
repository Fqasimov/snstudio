"""Writes the JSON the web demo reads, so the demo shows the engine's real output."""

import json
from datetime import timedelta

from . import checks, forecast
from .demo_data import MARKETPLACES

DEMO_DAYS = 180


def export(con, today, path) -> None:
    products = [dict(r) for r in con.execute("SELECT * FROM products ORDER BY rowid")]
    index = {p["sku"]: i for i, p in enumerate(products)}
    days = [(today - timedelta(days=DEMO_DAYS - i)).isoformat() for i in range(DEMO_DAYS)]
    pos = {d: i for i, d in enumerate(days)}
    sales = [{mp: [] for mp in MARKETPLACES} for _ in days]
    for r in con.execute("SELECT * FROM sales_daily WHERE date >= ?", (days[0],)):
        price = r["revenue"] / r["bought"] if r["bought"] else products[index[r["sku"]]]["price"] * 0.75
        sales[pos[r["date"]]][r["marketplace"]].append([index[r["sku"]], r["ordered"], r["bought"], r["returned"], round(price)])
    stock = [[0, 0, 0] for _ in products]
    for r in con.execute("SELECT * FROM stock"):
        stock[index[r["sku"]]][list(MARKETPLACES).index(r["marketplace"])] = r["qty"]

    from . import model as M
    hist = M.load_history(con, today)
    series, weeks = hist.sales, hist.weeks
    plans = []
    for p in forecast.plan(con, today):
        d = p.as_dict()
        d["i"] = index[p.sku]
        d["history"] = [round(x) for x in series.get(p.sku, [0] * forecast.WEEKS_HISTORY)[-52:]]
        plans.append(d)

    data = {
        "today": today.isoformat(), "days": days, "history_weeks": [w.isoformat() for w in weeks[-52:]],
        "products": [[p["sku"], p["name"], p["color"], p["size"], p["price"], p["kind"], p["cost"]] for p in products],
        "sales": sales, "stock": stock, "plans": plans,
        "terms": [dict(r) for r in con.execute("SELECT * FROM supply_terms ORDER BY kind")],
        "tuning": [dict(r) for r in con.execute("SELECT * FROM forecast_params ORDER BY kind")],
        "backtest": forecast.backtest(con, today), "best_months": forecast.best_months(con),
        "checks": checks.run(con, today),
    }
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"), default=str)
