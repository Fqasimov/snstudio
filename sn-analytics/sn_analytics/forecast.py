"""Purchase planning: how many to order, when, and when each item runs out.

The demand forecast comes from model.py (and ml.py where it proved more accurate); this module
turns it into orders. Every number can be explained: see Plan.why.

Order = demand in the 4 weeks after a batch ordered today would arrive
        + safety stock − what will still be left when it arrives,
        rounded up to the minimum batch.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta

from . import evaluate, model as M

WEEKS_HISTORY = M.WEEKS
REVIEW_WEEKS = 4          # orders are placed roughly once a month
SERVICE_Z = 1.28          # safety stock for ~90% chance of not running out
OVERSTOCK_WEEKS = 26      # more than half a year of stock = excess
week_start = M.week_start


@dataclass
class Plan:
    sku: str
    name: str
    kind: str
    size: str
    stock: int
    incoming: int
    weekly_now: float                 # forecast for the current week
    weekly_next: list[float]          # next 12 weeks
    lead_time_days: int
    min_batch: int
    safety_stock: int
    order_qty: int
    order_by: date | None             # last day to place the order without running out
    stockout: date | None             # when stock + incoming runs out with no new order
    status: str                       # urgent | order | ok | excess | low_demand | no_sales
    leftover_after_season: int        # projected stock left in 26 weeks without a new order
    why: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        d = asdict(self)
        for k in ("order_by", "stockout"):
            d[k] = d[k].isoformat() if d[k] else None
        d["weekly_now"] = round(d["weekly_now"], 1)
        d["weekly_next"] = [round(x, 1) for x in d["weekly_next"]]
        return d


def load_params(con) -> dict[str, dict]:
    """Settings per product kind chosen by tune(); kinds without a row use the defaults and the statistical model."""
    return {r["kind"]: {"level_weeks": r["level_weeks"], "smooth_weeks": r["smooth_weeks"], "model": r["model"]}
            for r in con.execute("SELECT * FROM forecast_params")}


def forecasts(con, h: M.History, params: dict[str, dict]) -> dict[str, M.Forecast]:
    """Demand forecast per sku from the model that won for its product kind."""
    fc = M.forecast_stat(h, params)
    ml_kinds = {k for k, p in params.items() if p.get("model") == "ml"}
    if ml_kinds:
        from . import ml
        fc.update(ml.correct(con, h, fc, kinds=ml_kinds))
    return fc


def plan(con, cutoff: date | None = None, sku: str | None = None, params: dict[str, dict] | None = None) -> list[Plan]:
    cutoff = cutoff or date.today()
    params = load_params(con) if params is None else params
    h = M.load_history(con, cutoff)
    fc = forecasts(con, h, params)
    terms = {r["kind"]: dict(r) for r in con.execute("SELECT * FROM supply_terms")}
    stock = {r["sku"]: r["q"] for r in con.execute("SELECT sku, SUM(qty) q FROM stock GROUP BY sku")}
    incoming = {r["sku"]: r["q"] for r in con.execute("SELECT sku, SUM(qty) q FROM incoming WHERE eta >= ? GROUP BY sku", (cutoff.isoformat(),))}
    this_week = week_start(cutoff)

    out = []
    for s, p in h.products.items():
        if sku and s != sku:
            continue
        f = fc[s]
        future, info = f.weekly, f.info
        daily = lambda day: future[min(len(future) - 1, (week_start(day) - this_week).days // 7)] / 7
        demand = lambda a, b: sum(daily(cutoff + timedelta(days=k)) for k in range(a, b))

        t = terms.get(p["kind"], {"lead_time_days": 28, "min_batch": 1})
        lead, batch = t["lead_time_days"], t["min_batch"]
        have, inc = stock.get(s, 0), incoming.get(s, 0)
        safety = round(SERVICE_Z * info.get("sigma", 0) * math.sqrt(lead / 7))

        left, run_out = have + inc, None
        for k in range(365):
            left -= daily(cutoff + timedelta(days=k))
            if left <= 0:
                run_out = cutoff + timedelta(days=k)
                break
        arrival = lead                                   # days from today until a batch ordered today arrives
        at_arrival = have + inc - demand(0, arrival)     # negative = sales lost before the batch arrives
        after = demand(arrival, arrival + REVIEW_WEEKS * 7)
        need = after + safety - max(0.0, at_arrival)
        season_after = demand(arrival, arrival + 26 * 7)
        order_by = None
        if run_out:
            safety_days = safety / max(daily(run_out), 1e-6)   # stock must still hold the safety level on arrival
            order_by = run_out - timedelta(days=lead + round(min(safety_days, 21)))
        leftover = max(0, round(have + inc - sum(future[:26])))

        qty = 0 if need <= 0 else max(batch, math.ceil(need))
        level = info.get("level", future[0])
        if level < 0.05 and have + inc == 0:
            status = "no_sales"
        elif qty and season_after < batch:
            status, qty = "low_demand", 0                # a minimum batch would not sell within half a year
        elif qty and run_out and run_out < cutoff + timedelta(days=arrival):
            status = "urgent"                            # runs out before any new batch can arrive
        elif qty and order_by and order_by <= cutoff + timedelta(days=14):
            status = "order"
        elif have + inc > sum(future[:OVERSTOCK_WEEKS]) and have + inc > batch:
            status = "excess"
        else:
            status, qty = "ok", 0

        kind_prm = {**M.DEFAULT_PARAMS, "model": "stat", **params.get(p["kind"], {})}
        recent = info.get("recent", [])
        out.append(Plan(
            sku=s, name=p["name"], kind=p["kind"], size=p["size"] or "", stock=have, incoming=inc,
            weekly_now=future[0], weekly_next=future[:12], lead_time_days=lead, min_batch=batch,
            safety_stock=safety, order_qty=qty, order_by=order_by, stockout=run_out, status=status,
            leftover_after_season=leftover,
            why={
                "sold_last_weeks": [round(h.sales[s][i]) for i in range(WEEKS_HISTORY - len(recent), WEEKS_HISTORY)],
                "instock_days_last_weeks": [None if d is None else int(d) for d in info.get("instock_recent", [])],
                "level_per_avg_week": round(level, 2),
                "season_now": round(info.get("season_now", 1.0), 2),
                "season_peak_week": info.get("season_peak_week"),
                "kind_growth_per_month_pct": round(100 * ((1 + info.get("growth", 0.0)) ** 4.33 - 1), 1),
                "discount_effect": round(info.get("elasticity", 0.0), 2),
                "size_share_of_article": round(info["size_share"], 2) if "size_share" in info else None,
                "own_history_weight": round(info["own_weight"], 2) if "own_weight" in info else None,
                "ml_correction": round(info["ml_factor"], 2) if "ml_factor" in info else None,
                "demand_before_arrival": round(demand(0, arrival)),
                "stock_at_arrival": round(at_arrival),
                "demand_after_arrival_4w": round(after),
                "demand_after_arrival_26w": round(season_after),
                "weekly_noise": round(info.get("sigma", 0.0), 2),
                "raw_need": round(need, 1),
                "settings": kind_prm,
            },
        ))
    order = {"urgent": 0, "order": 1, "excess": 2, "low_demand": 3, "ok": 4, "no_sales": 5}
    out.sort(key=lambda x: (order[x.status], x.order_by or date.max, -x.weekly_now))
    return out


def best_months(con, kind: str | None = None) -> list[dict]:
    """Average monthly profit by product kind: when each kind earns the most."""
    q = """SELECT p.kind, CAST(strftime('%m', s.date) AS INT) m, strftime('%Y', s.date) y,
                  SUM(s.bought) sold, SUM(s.revenue) rev,
                  SUM(s.revenue - s.commission - s.logistics - s.bought * COALESCE(p.cost, 0)) profit
           FROM sales_daily s JOIN products p USING (sku) {w} GROUP BY p.kind, y, m"""
    rows = con.execute(q.format(w="WHERE p.kind = ?" if kind else ""), (kind,) if kind else ())
    agg: dict[tuple[str, int], list] = {}
    for r in rows:
        agg.setdefault((r["kind"], r["m"]), []).append((r["sold"], r["rev"], r["profit"]))
    out = []
    for (k, m), vals in sorted(agg.items()):
        n = len(vals)
        out.append({"kind": k, "month": m, "avg_sold": round(sum(v[0] for v in vals) / n),
                    "avg_revenue": round(sum(v[1] for v in vals) / n), "avg_profit": round(sum(v[2] for v in vals) / n)})
    return out


def backtest(con, cutoff: date, weeks_ahead: int = 4, params: dict | None = None) -> dict:
    """The forecast made `weeks_ahead` weeks ago vs what actually sold, per item over those weeks
    (in-stock weeks only). Error = Σ|forecast − actual| / Σ actual of the per-item totals."""
    params = load_params(con) if params is None else params
    past = cutoff - timedelta(weeks=weeks_ahead)
    full = M.load_history(con, cutoff)
    h = M.load_history(con, past)
    fc = forecasts(con, h, params)
    start = full.weeks.index(week_start(past))
    rows, err, tot = [], 0.0, 0.0
    for s, f in fc.items():
        pred = act = 0.0
        for j in range(weeks_ahead):
            d = full.instock[s][start + j]
            if d is not None and d < evaluate.FULL_WEEK_DAYS:
                continue
            pred += f.weekly[j]
            act += full.sales[s][start + j]
        err += abs(pred - act)
        tot += act
        if act >= 5 or pred >= 5:
            rows.append({"sku": s, "name": h.products[s]["name"], "forecast": round(pred), "actual": round(act),
                         "error_pct": round(100 * (pred - act) / max(act, 1))})
    rows.sort(key=lambda r: -abs(r["forecast"] - r["actual"]))
    return {"from": week_start(past).isoformat(), "to": week_start(cutoff).isoformat(),
            "wape_pct": round(100 * err / max(tot, 1), 1), "worst": rows[:10]}


GRID = {"level_weeks": [3, 4, 6, 8, 12], "smooth_weeks": [1, 2, 3, 4]}


def tune(con, today: date, with_ml: bool = True, min_gain_pct: float = 1.0) -> list[dict]:
    """Choose, per product kind, the settings and the model (statistical or ML-corrected) that were most
    accurate on the brand's own history.

    Replays forecasts at 13 past dates (every 4 weeks, scoring the 8-week total per item). The 9 older
    dates choose; the 4 most recent are held out to check the choice. A kind only changes away from the
    defaults if the change wins by `min_gain_pct` points on the older dates and is not worse on the held-out ones."""
    kinds = [r["kind"] for r in con.execute("SELECT DISTINCT kind FROM products")]
    dates = evaluate.origins(today)
    train, hold = dates[:9], dates[9:]
    raw = lambda res, k: res["_raw_total_kind"].get(k, [0.0, 0.0, 0.0])
    wape = lambda acc: 100 * acc[0] / max(acc[1], 1)
    stat_only = lambda h, p: M.forecast_stat(h, p)
    run = lambda prm, ds: evaluate.evaluate(con, today, {"stat": stat_only}, params=prm, origin_list=ds)["stat"]

    combos = [{"level_weeks": l, "smooth_weeks": m} for l in GRID["level_weeks"] for m in GRID["smooth_weeks"]]
    train_scores = {tuple(c.values()): run({k: c for k in kinds}, train) for c in combos}
    default = tuple(M.DEFAULT_PARAMS.values())
    base = {**M.DEFAULT_PARAMS, "model": "stat"}
    chosen: dict[str, dict] = {}
    for k in kinds:
        if raw(train_scores[default], k)[1] < 50:
            continue
        best = min(train_scores, key=lambda key: wape(raw(train_scores[key], k)))
        gain = wape(raw(train_scores[default], k)) - wape(raw(train_scores[best], k))
        chosen[k] = dict(zip(M.DEFAULT_PARAMS, best if gain >= min_gain_pct else default), model="stat")

    hold_default = run({}, hold)
    hold_tuned = run(chosen, hold)
    for k in list(chosen):  # settings that look better on the past but worse on the latest months are not adopted
        if wape(raw(hold_tuned, k)) > wape(raw(hold_default, k)):
            chosen[k] = dict(base)
    final_hold = run(chosen, hold)

    ml_report = None
    if with_ml:
        from . import ml
        ml_report = ml.select(con, today, chosen, train, hold, min_gain_pct)   # sets chosen[k]["model"] = "ml" where it wins
        final_hold = ml_report.pop("_hold_final", final_hold)

    con.execute("DELETE FROM forecast_params")
    result = []
    for k, prm in chosen.items():
        e_now, e_def = wape(raw(final_hold, k)), wape(raw(hold_default, k))
        con.execute("INSERT INTO forecast_params (kind, level_weeks, smooth_weeks, model, error_pct, default_error_pct, tuned_at) VALUES (?,?,?,?,?,?,?)",
                    (k, prm["level_weeks"], prm["smooth_weeks"], prm["model"], round(e_now, 1), round(e_def, 1), today.isoformat()))
        result.append({"kind": k, **prm, "adopted": prm != base,
                       "holdout_error_pct": round(e_now, 1), "holdout_default_error_pct": round(e_def, 1)})
    con.commit()
    result.append({"kind": "ВСЕ", "holdout_error_pct": final_hold["total"]["wape"], "holdout_default_error_pct": hold_default["total"]["wape"],
                   "combinations_tested": len(combos), "past_dates": len(train), "held_out_dates": len(hold), "ml": ml_report})
    return result
