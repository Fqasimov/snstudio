"""Rolling evaluation: replay each model at many past dates and compare with what happened.

Fairness rules:
- a model only sees data from before each replay date;
- only weeks where the item was in stock (6+ days) are scored: when an item was sold out,
  low sales are the shop's problem, not the forecast's;
- "за 8 нед": error of each item's 8-week total, which is what an order depends on;
  "по неделям": error week by week, which for a single size is mostly random noise;
- WAPE = Σ|forecast − actual| / Σ actual (lower is better); bias = Σ(forecast − actual) / Σ actual
  (negative = forecasts too low, which leads to running out).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Callable

from . import model as M

FULL_WEEK_DAYS = 6


def origins(today: date, count: int = 13, step_weeks: int = 4, horizon: int = 8) -> list[date]:
    last = M.week_start(today) - timedelta(weeks=horizon)
    return [last - timedelta(weeks=step_weeks * k) for k in range(count)][::-1]


def evaluate(con, today: date, forecasters: dict[str, Callable], count: int = 13, step_weeks: int = 4, horizon: int = 8,
             params: dict | None = None, horizons: tuple = ((1, 4), (5, 8)), origin_list: list[date] | None = None) -> dict:
    full = M.load_history(con, today)
    pos = {w: i for i, w in enumerate(full.weeks)}
    scores: dict[str, dict] = {}
    for o in (origin_list or origins(today, count, step_weeks, horizon)):
        h = M.load_history(con, o)
        start = pos[M.week_start(o)]
        for name, fn in forecasters.items():
            fc = fn(h, params)
            sc = scores.setdefault(name, {"all": [0.0, 0.0, 0.0], "kind": {}, "h": {hz: [0.0, 0.0, 0.0] for hz in horizons},
                                          "total": [0.0, 0.0, 0.0], "total_kind": {}})
            for s, f in fc.items():
                kind = h.products[s]["kind"]
                tf = ta = 0.0
                for j in range(horizon):
                    i = start + j
                    if i >= len(full.weeks):
                        break
                    stock_days = full.instock[s][i]
                    if stock_days is not None and stock_days < FULL_WEEK_DAYS:
                        continue
                    a, p = full.sales[s][i], f.weekly[j]
                    tf += p
                    ta += a
                    for acc in [sc["all"], sc["kind"].setdefault(kind, [0.0, 0.0, 0.0])] + [sc["h"][hz] for hz in horizons if hz[0] <= j + 1 <= hz[1]]:
                        acc[0] += abs(p - a)
                        acc[1] += a
                        acc[2] += p - a
                for acc in (sc["total"], sc["total_kind"].setdefault(kind, [0.0, 0.0, 0.0])):
                    acc[0] += abs(tf - ta)
                    acc[1] += ta
                    acc[2] += tf - ta
    fmt = lambda acc: {"wape": round(100 * acc[0] / max(acc[1], 1), 1), "bias": round(100 * acc[2] / max(acc[1], 1), 1)}
    return {name: {**fmt(sc["all"]), "total": fmt(sc["total"]), "total_by_kind": {k: fmt(v) for k, v in sorted(sc["total_kind"].items())},
                   "_raw_total_kind": sc["total_kind"], "by_horizon": {f"{a}-{b}": fmt(sc["h"][(a, b)]) for a, b in horizons},
                   "by_kind": {k: fmt(v) for k, v in sorted(sc["kind"].items())}, "_raw_kind": sc["kind"]}
            for name, sc in scores.items()}


def table(results: dict) -> str:
    lines = [f"{'модель':<16}{'за 8 нед':>9}{'по неделям':>12}{'смещение':>10}{'нед 1-4':>9}{'нед 5-8':>9}"]
    for name, r in sorted(results.items(), key=lambda x: x[1]["total"]["wape"]):
        h = r["by_horizon"]
        lines.append(f"{name:<16}{r['total']['wape']:>8}%{r['wape']:>11}%{r['bias']:>9}%{h['1-4']['wape']:>8}%{h['5-8']['wape']:>8}%")
    return "\n".join(lines)
