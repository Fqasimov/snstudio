"""Purchase planning: how many to order, when, and when each item runs out.

Plain arithmetic on the sales history, so every number can be explained and checked.
No AI model is involved here; the assistant only reads these results.

Method, per артикул-размер:
1. Weekly net sales (выкупы) across all marketplaces.
2. Seasonal index per product kind and week of year, from the last two years of that kind
   (pooled over all products of the kind, so a new size still gets a season shape).
3. Current level = recent weeks divided by their seasonal index (de-seasonalised average).
4. Forecast for week t = level × seasonal index of week t.
5. Order = demand from now until the next order could arrive (lead time + review period)
   + safety stock − stock on marketplaces − goods already in production, rounded to the minimum batch.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta

WEEKS_HISTORY = 104
DEFAULT_PARAMS = {"level_weeks": 6, "smooth_weeks": 2}   # replaced per product kind by tune()
REVIEW_WEEKS = 4          # orders are placed roughly once a month
SERVICE_Z = 1.28          # safety stock for ~90% chance of not running out
OVERSTOCK_WEEKS = 26      # more than half a year of stock = excess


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


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _weekly(con, cutoff: date) -> tuple[dict[str, list[float]], list[date]]:
    """Net sales per sku per week, oldest first, for full weeks before `cutoff`'s week."""
    last = week_start(cutoff)                      # current (incomplete) week is excluded
    weeks = [last - timedelta(weeks=WEEKS_HISTORY - i) for i in range(WEEKS_HISTORY)]
    idx = {w: i for i, w in enumerate(weeks)}
    series: dict[str, list[float]] = {}
    rows = con.execute("SELECT date, sku, SUM(bought) b FROM sales_daily WHERE date >= ? AND date < ? GROUP BY date, sku",
                       (weeks[0].isoformat(), last.isoformat()))
    for r in rows:
        i = idx.get(week_start(date.fromisoformat(r["date"])))
        if i is not None:
            series.setdefault(r["sku"], [0.0] * WEEKS_HISTORY)[i] += r["b"]
    return series, weeks


def yearly_growth(values: list[float]) -> float:
    """Weekly growth rate from comparing the last 52 weeks with the 52 before (seasonality cancels out).
    0 when there is less than two years of history."""
    if len(values) < 104 or sum(values[-104:-52]) <= 0:
        return 0.0
    annual = sum(values[-52:]) / sum(values[-104:-52])
    return max(-0.005, min(0.01, annual ** (1 / 52) - 1))      # capped: -0.5%..+1% a week


def seasonal_index(kind_series: list[float], weeks: list[date], smooth_weeks: int = 2) -> tuple[dict[int, float], float]:
    """Week-of-year -> demand relative to an average week (1.0), and the weekly growth rate.

    Each week is compared with the brand's growth curve, not with a calendar-year average:
    the brand grows, and a plain yearly average would make the start of every year look weaker."""
    first = next((i for i, v in enumerate(kind_series) if v > 0), None)
    # growth needs two full years of data; a year with missing weeks would look like fake growth
    growth = yearly_growth(kind_series) if first is not None and len(kind_series) - first >= 104 else 0.0
    if first is None or len(kind_series) - first < 8:
        return {w: 1.0 for w in range(1, 54)}, growth
    # weeks before the first sale are "no data yet" (marketplace not connected), not zero demand
    kind_series, weeks = kind_series[first:], weeks[first:]
    n = len(kind_series)
    curve = [(1 + growth) ** (i - (n - 1) / 2) for i in range(n)]
    base = sum(kind_series) / sum(curve)
    ratios: dict[int, list[float]] = {}
    for i, v in enumerate(kind_series):
        ratios.setdefault(weeks[i].isocalendar()[1], []).append(v / (base * curve[i]))
    raw = {w: sum(v) / len(v) for w, v in ratios.items()}
    smooth = {}
    for w in range(1, 54):                          # ±smooth_weeks moving average, wraps around the year
        near = [raw.get((w + k - 1) % 53 + 1) for k in range(-smooth_weeks, smooth_weeks + 1)]
        near = [x for x in near if x is not None]
        smooth[w] = max(0.02, sum(near) / len(near)) if near else 1.0
    return smooth, growth


def load_params(con) -> dict[str, dict]:
    """Tuned settings per product kind (see tune()); kinds without a row use DEFAULT_PARAMS."""
    return {r["kind"]: {"level_weeks": r["level_weeks"], "smooth_weeks": r["smooth_weeks"]}
            for r in con.execute("SELECT * FROM forecast_params")}


def plan(con, cutoff: date | None = None, sku: str | None = None, params: dict[str, dict] | None = None) -> list[Plan]:
    cutoff = cutoff or date.today()
    params = load_params(con) if params is None else params
    prm = lambda kind: {**DEFAULT_PARAMS, **params.get(kind, {})}
    series, weeks = _weekly(con, cutoff)
    products = {r["sku"]: dict(r) for r in con.execute("SELECT * FROM products")}
    terms = {r["kind"]: dict(r) for r in con.execute("SELECT * FROM supply_terms")}
    stock = {r["sku"]: r["q"] for r in con.execute("SELECT sku, SUM(qty) q FROM stock GROUP BY sku")}
    incoming = {r["sku"]: r["q"] for r in con.execute("SELECT sku, SUM(qty) q FROM incoming WHERE eta >= ? GROUP BY sku", (cutoff.isoformat(),))}

    by_kind: dict[str, list[float]] = {}
    for s, vals in series.items():
        k = products.get(s, {}).get("kind")
        if k:
            acc = by_kind.setdefault(k, [0.0] * WEEKS_HISTORY)
            for i, v in enumerate(vals):
                acc[i] += v
    indexes = {k: seasonal_index(v, weeks, prm(k)["smooth_weeks"]) for k, v in by_kind.items()}
    flat = ({w: 1.0 for w in range(1, 54)}, 0.0)

    out = []
    for s, p in products.items():
        if sku and s != sku:
            continue
        vals = series.get(s, [0.0] * WEEKS_HISTORY)
        idx, growth = indexes.get(p["kind"], flat)
        woy = lambda d: idx[d.isocalendar()[1]]

        level_weeks = prm(p["kind"])["level_weeks"]
        recent = list(range(WEEKS_HISTORY - level_weeks, WEEKS_HISTORY))
        level = sum(vals[i] for i in recent) / max(1e-6, sum(woy(weeks[i]) for i in recent))
        resid = [vals[i] - level * woy(weeks[i]) for i in range(WEEKS_HISTORY - 12, WEEKS_HISTORY)]
        sigma = math.sqrt(sum(r * r for r in resid) / len(resid))

        this_week = week_start(cutoff)
        future = [level * woy(this_week + timedelta(weeks=k)) * (1 + growth) ** (k + level_weeks / 2) for k in range(52)]
        daily = lambda day: future[min(51, (week_start(day) - this_week).days // 7)] / 7

        t = terms.get(p["kind"], {"lead_time_days": 28, "min_batch": 1})
        lead, batch = t["lead_time_days"], t["min_batch"]
        have, inc = stock.get(s, 0), incoming.get(s, 0)
        safety = round(SERVICE_Z * sigma * math.sqrt(lead / 7))

        # day-by-day depletion of what we have (incoming counted on its ETA would be finer; kept simple)
        left, run_out = have + inc, None
        for k in range(365):
            left -= daily(cutoff + timedelta(days=k))
            if left <= 0:
                run_out = cutoff + timedelta(days=k)
                break
        demand = lambda a, b: sum(daily(cutoff + timedelta(days=k)) for k in range(a, b))
        arrival = lead                                   # days from today until a batch ordered today arrives
        at_arrival = have + inc - demand(0, arrival)     # negative = sales lost before the batch arrives
        after = demand(arrival, arrival + REVIEW_WEEKS * 7)
        need = after + safety - max(0.0, at_arrival)
        season_after = demand(arrival, arrival + 26 * 7)
        order_by = None
        if run_out:
            # stock must still hold the safety level when the new batch arrives
            safety_days = safety / max(daily(run_out), 1e-6)
            order_by = run_out - timedelta(days=lead + round(min(safety_days, 21)))
        leftover = max(0, round(have + inc - sum(future[:26])))

        qty = 0 if need <= 0 else max(batch, math.ceil(need))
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

        out.append(Plan(
            sku=s, name=p["name"], kind=p["kind"], size=p["size"] or "", stock=have, incoming=inc,
            weekly_now=future[0], weekly_next=future[:12], lead_time_days=lead, min_batch=batch,
            safety_stock=safety, order_qty=qty,
            order_by=order_by, stockout=run_out, status=status, leftover_after_season=leftover,
            why={
                "sold_last_weeks": [round(vals[i]) for i in recent],
                "level_per_avg_week": round(level, 2),
                "season_now": round(woy(this_week), 2),
                "season_peak_week": max(idx, key=idx.get),
                "demand_before_arrival": round(demand(0, arrival)),
                "stock_at_arrival": round(at_arrival),
                "demand_after_arrival_4w": round(after),
                "demand_after_arrival_26w": round(season_after),
                "weekly_noise": round(sigma, 2),
                "kind_growth_per_month_pct": round(100 * ((1 + growth) ** 4.33 - 1), 1),
                "raw_need": round(need, 1),
                "settings": prm(p["kind"]),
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


def backtest(con, cutoff: date, weeks_ahead: int = 4, params: dict[str, dict] | None = None) -> dict:
    """Forecast as if it were `weeks_ahead` weeks ago and compare with what actually sold.
    WAPE = sum of |forecast - actual| / sum of actual, over all items (lower is better)."""
    past = cutoff - timedelta(weeks=weeks_ahead)
    plans = plan(con, past, params=params)
    actual = {r["sku"]: r["b"] for r in con.execute(
        "SELECT sku, SUM(bought) b FROM sales_daily WHERE date >= ? AND date < ? GROUP BY sku",
        (week_start(past).isoformat(), week_start(cutoff).isoformat()))}
    rows, by_kind = [], {}
    for p in plans:
        pred, act = sum(p.weekly_next[:weeks_ahead]), actual.get(p.sku, 0)
        k = by_kind.setdefault(p.kind, [0.0, 0.0])
        k[0] += abs(pred - act)
        k[1] += act
        if act >= 5 or pred >= 5:
            rows.append({"sku": p.sku, "name": p.name, "forecast": round(pred), "actual": act, "error_pct": round(100 * (pred - act) / max(act, 1))})
    rows.sort(key=lambda r: -abs(r["forecast"] - r["actual"]))
    err, tot = sum(v[0] for v in by_kind.values()), sum(v[1] for v in by_kind.values())
    return {"from": week_start(past).isoformat(), "to": week_start(cutoff).isoformat(),
            "wape_pct": round(100 * err / max(tot, 1), 1), "worst": rows[:10],
            "by_kind": {k: {"abs_error": v[0], "actual": v[1]} for k, v in by_kind.items()}}


GRID = {"level_weeks": [3, 4, 6, 8, 12], "smooth_weeks": [1, 2, 3, 4]}


def tune(con, today: date, cutoffs: int = 6, step_weeks: int = 4, min_gain_pct: float = 1.0) -> list[dict]:
    """Pick the forecast settings per product kind that were most accurate on the brand's own history.

    Replays the forecast at past dates (every `step_weeks` weeks, starting one step back) for every
    combination in GRID and keeps, per kind, the one with the lowest total error. A kind keeps the
    default settings unless the best one is at least `min_gain_pct` points better, so noise does not
    move the settings. The most recent period is held out and reported separately: it shows how the
    chosen settings do on weeks they were not chosen on."""
    kinds = [r["kind"] for r in con.execute("SELECT DISTINCT kind FROM products")]
    combos = [{"level_weeks": l, "smooth_weeks": m} for l in GRID["level_weeks"] for m in GRID["smooth_weeks"]]

    def errors(params_for_all: dict, dates: list[date]) -> dict[str, list[float]]:
        acc: dict[str, list[float]] = {}
        for d in dates:
            for k, v in backtest(con, d, params=params_for_all)["by_kind"].items():
                a = acc.setdefault(k, [0.0, 0.0])
                a[0] += v["abs_error"]
                a[1] += v["actual"]
        return acc

    train = [today - timedelta(weeks=step_weeks * i) for i in range(1, cutoffs + 1)]
    score = {tuple(c.values()): errors({k: c for k in kinds}, train) for c in combos}
    wape = lambda acc, k: 100 * acc[k][0] / max(acc[k][1], 1)
    default_key = tuple(DEFAULT_PARAMS.values())

    chosen: dict[str, dict] = {}
    for k in kinds:
        if k not in score[default_key] or score[default_key][k][1] < 20:   # too few sales to tune on
            continue
        best = min(score, key=lambda key: wape(score[key], k))
        key = best if wape(score[default_key], k) - wape(score[best], k) >= min_gain_pct else default_key
        chosen[k] = dict(zip(DEFAULT_PARAMS, key))

    holdout_default = errors({}, [today])
    holdout_tuned = errors(chosen, [today])
    # safeguard: settings that look better on the past but worse on the latest month are not adopted
    for k in list(chosen):
        if k in holdout_tuned and wape(holdout_tuned, k) > wape(holdout_default, k):
            chosen[k] = dict(DEFAULT_PARAMS)
    holdout_tuned = errors(chosen, [today])
    con.execute("DELETE FROM forecast_params")
    result = []
    for k, prm in chosen.items():
        tuned, base = wape(holdout_tuned, k), wape(holdout_default, k)
        con.execute("INSERT INTO forecast_params VALUES (?,?,?,?,?,?)", (k, prm["level_weeks"], prm["smooth_weeks"], round(tuned, 1), round(base, 1), today.isoformat()))
        result.append({"kind": k, **prm, "adopted": prm != DEFAULT_PARAMS, "train_error_pct": round(wape(score[tuple(prm.values())], k), 1),
                       "holdout_error_pct": round(tuned, 1), "holdout_default_error_pct": round(base, 1)})
    con.commit()
    total = lambda acc: round(100 * sum(v[0] for v in acc.values()) / max(sum(v[1] for v in acc.values()), 1), 1)
    result.append({"kind": "ВСЕ", "holdout_error_pct": total(holdout_tuned), "holdout_default_error_pct": total(holdout_default),
                   "combinations_tested": len(combos), "past_dates": len(train)})
    return result
