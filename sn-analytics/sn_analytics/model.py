"""Demand forecasting models. A model takes the sales history up to a date and returns, per
артикул-размер, expected net sales (выкупы) for each of the next 52 weeks, assuming the item is
in stock and at its regular price.

Models:
- "v1": the first version (level × season × growth on raw weekly sales).
- "stat": the improved statistical model. Compared with v1 it
    1) treats sold-out days as missing, not as zero demand,
    2) removes the effect of past discounts from the level,
    3) pulls slow sizes towards their article (all sizes together) × the size's share.
- "ml": "stat" corrected by a CatBoost model trained on past forecast errors (see ml.py).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

WEEKS = 104
HORIZON = 52
DEFAULT_PARAMS = {"level_weeks": 6, "smooth_weeks": 2}
MIN_INSTOCK_DAYS = 3        # a week with fewer in-stock days says too little about demand


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


@dataclass
class History:
    cutoff: date
    weeks: list[date]                                   # week starts, oldest first; the current week is excluded
    products: dict[str, dict]
    sales: dict[str, list[float]]                       # net sales (выкупы) per week
    instock: dict[str, list[float | None]]              # in-stock days per week; None = no stock history
    price: dict[str, list[float | None]]                # average WB price per week; None = unknown
    kinds: dict[str, list[str]] = field(default_factory=dict)
    articles: dict[str, list[str]] = field(default_factory=dict)


def load_history(con, cutoff: date) -> History:
    last = week_start(cutoff)
    weeks = [last - timedelta(weeks=WEEKS - i) for i in range(WEEKS)]
    idx = {w: i for i, w in enumerate(weeks)}
    first = weeks[0].isoformat()
    products = {r["sku"]: dict(r) for r in con.execute("SELECT * FROM products")}
    sales = {s: [0.0] * WEEKS for s in products}
    daily_sold: dict[tuple[str, str], int] = {}
    for r in con.execute("SELECT date, sku, SUM(bought) b, SUM(ordered) o FROM sales_daily WHERE date >= ? AND date < ? GROUP BY date, sku",
                         (first, last.isoformat())):
        i = idx.get(week_start(date.fromisoformat(r["date"])))
        if i is not None and r["sku"] in sales:
            sales[r["sku"]][i] += r["b"]
            daily_sold[(r["sku"], r["date"])] = r["o"]
    instock: dict[str, list[float | None]] = {s: [None] * WEEKS for s in products}
    prev_qty: dict[str, int] = {}
    before = (weeks[0] - timedelta(days=1)).isoformat()
    for r in con.execute("SELECT date, sku, qty FROM stock_daily WHERE date >= ? AND date < ? ORDER BY sku, date", (before, last.isoformat())):
        s, d = r["sku"], r["date"]
        i = idx.get(week_start(date.fromisoformat(d)))
        if i is not None and s in instock:
            # a day counts as in stock only if there was stock at its start (the previous evening);
            # a day that sold out at noon lost demand and must not count as a full day
            start_qty = prev_qty.get(s)
            ok = (start_qty > 0) if start_qty is not None else (r["qty"] > 0 or daily_sold.get((s, d), 0) > 0)
            instock[s][i] = (instock[s][i] or 0.0) + (1.0 if ok else 0.0)
        prev_qty[s] = r["qty"]
    psum: dict[tuple[str, int], list[float]] = {}
    for r in con.execute("SELECT sku, date, price FROM price_daily WHERE date >= ? AND date < ?", (first, last.isoformat())):
        i = idx.get(week_start(date.fromisoformat(r["date"])))
        if i is not None and r["sku"] in products:
            a = psum.setdefault((r["sku"], i), [0.0, 0])
            a[0] += r["price"]
            a[1] += 1
    price: dict[str, list[float | None]] = {s: [None] * WEEKS for s in products}
    for (s, i), (tot, n) in psum.items():
        price[s][i] = tot / n
    h = History(cutoff, weeks, products, sales, instock, price)
    for s, p in products.items():
        h.kinds.setdefault(p["kind"], []).append(s)
        h.articles.setdefault(p["article"], []).append(s)
    return h


# ---------------------------------------------------------------- helpers

def yearly_growth(values: list[float | None], min_pairs: int = 12) -> float:
    """Weekly growth rate from comparing each week with the same week a year earlier.
    Uses every pair of weeks that both have data (up to the last 52), so it works with less than
    two years of history; seasonality cancels out because each pair is the same time of year.
    0 if fewer than `min_pairs` such pairs."""
    pairs = [(values[i], values[i - 52]) for i in range(max(52, len(values) - 52), len(values))
             if values[i] is not None and values[i - 52] is not None]
    if len(pairs) < min_pairs:
        return 0.0
    now, before = sum(a for a, _ in pairs), sum(b for _, b in pairs)
    if before <= 0:
        return 0.0
    return max(-0.01, min(0.015, (now / before) ** (1 / 52) - 1))   # capped: about -40%..+100% a year


def seasonal_index(series: list[float | None], weeks: list[date], smooth_weeks: int) -> tuple[dict[int, float], float]:
    """Week-of-year -> demand relative to an average week, measured against the brand's growth curve.
    None values (no data, sold out) are skipped."""
    first = next((i for i, v in enumerate(series) if v), None)
    flat = {w: 1.0 for w in range(1, 54)}
    if first is None or WEEKS - first < 8:
        return flat, 0.0
    growth = yearly_growth([v if i >= first else None for i, v in enumerate(series)])
    pts = [(i, v) for i, v in enumerate(series) if i >= first and v is not None]
    if len(pts) < 8:
        return flat, growth
    mid = (WEEKS - 1 + first) / 2
    curve = {i: (1 + growth) ** (i - mid) for i, _ in pts}
    base = sum(v for _, v in pts) / sum(curve[i] for i, _ in pts)
    ratios: dict[int, list[float]] = {}
    for i, v in pts:
        ratios.setdefault(weeks[i].isocalendar()[1], []).append(v / (base * curve[i]))
    raw = {w: sum(v) / len(v) for w, v in ratios.items()}
    out = {}
    for w in range(1, 54):
        near = [raw.get((w + k - 1) % 53 + 1) for k in range(-smooth_weeks, smooth_weeks + 1)]
        near = [x for x in near if x is not None]
        out[w] = max(0.02, sum(near) / len(near)) if near else 1.0
    return out, growth


def regular_price(prices: list[float | None]) -> float | None:
    """The usual (non-discount) price: a high percentile of recent weekly prices."""
    vals = sorted(p for p in prices[-26:] if p)
    return vals[int(len(vals) * 0.8)] if vals else None


def adjusted_sales(h: History, sku: str, use_stock: bool) -> list[float | None]:
    """Weekly sales scaled up to a full week when the item was sold out part of the week.
    Weeks with almost no stock become None: they say nothing about demand."""
    out: list[float | None] = []
    for v, d in zip(h.sales[sku], h.instock[sku]):
        if not use_stock or d is None:
            out.append(v)
        elif d < MIN_INSTOCK_DAYS:
            out.append(None)
        else:
            out.append(v * 7 / d)
    if use_stock:  # before the product existed there is no stock and no sales: unknown, not zero
        first = next((i for i, (v, d) in enumerate(zip(h.sales[sku], h.instock[sku])) if v or d), WEEKS)
        out[:first] = [None] * first
    return out


# ---------------------------------------------------------------- statistical model

@dataclass
class Forecast:
    weekly: list[float]               # next HORIZON weeks
    info: dict


def forecast_stat(h: History, params: dict[str, dict] | None = None, *, use_stock=True, use_price=True, use_hierarchy=True) -> dict[str, Forecast]:
    params = params or {}
    prm = lambda kind: {**DEFAULT_PARAMS, **params.get(kind, {})}
    adj = {s: adjusted_sales(h, s, use_stock) for s in h.products}

    # price effect: weekly discount ratio and a per-kind elasticity estimated from the history
    disc: dict[str, list[float]] = {}
    for s in h.products:
        reg = regular_price(h.price[s]) if use_price else None
        disc[s] = [(p / reg if (reg and p) else 1.0) for p in h.price[s]]

    by_kind: dict[str, list[float | None]] = {}
    for k, skus in h.kinds.items():
        tot = []
        for i in range(WEEKS):
            vals = [adj[s][i] for s in skus if adj[s][i] is not None]
            tot.append(sum(vals) if vals else None)
        by_kind[k] = tot
    seasons = {k: seasonal_index(v, h.weeks, prm(k)["smooth_weeks"]) for k, v in by_kind.items()}
    elasticity = {k: (estimate_elasticity(h, skus, adj, disc, seasons[k][0]) if use_price else 0.0) for k, skus in h.kinds.items()}

    def deprice(s, i):  # sales at regular price
        v = adj[s][i]
        if v is None:
            return None
        e = elasticity[h.products[s]["kind"]]
        return v * disc[s][i] ** e if e else v

    def level_of(s, idx, lw):
        """De-seasonalised average over the last `lw` weeks with data (looks back further if needed)."""
        num = den = 0.0
        used = 0
        for i in range(WEEKS - 1, -1, -1):
            v = deprice(s, i)
            if v is None:
                continue
            num += v
            den += idx[h.weeks[i].isocalendar()[1]]
            used += 1
            if used >= lw:
                break
        return (num / den if den else 0.0), used, num

    this_week = week_start(h.cutoff)
    out: dict[str, Forecast] = {}
    article_level: dict[str, float] = {}
    for s, p in h.products.items():
        k = p["kind"]
        idx, growth = seasons[k]
        lw = prm(k)["level_weeks"]
        level, used, sold_in_window = level_of(s, idx, lw)
        info = {"level_own": level, "weeks_used": used, "elasticity": elasticity[k], "settings": prm(k)}
        if use_hierarchy:
            art = p["article"]
            if art not in article_level:
                article_level[art] = sum(level_of(x, idx, lw)[0] for x in h.articles[art])
            # the size's share of its article over the last 26 weeks (smoothed towards an equal split)
            sizes = h.articles[art]
            tot = {x: sum(v for v in adj[x][-26:] if v is not None) for x in sizes}
            all_tot = sum(tot.values())
            share = (tot[s] + 5 / len(sizes)) / (all_tot + 5) if all_tot or len(sizes) else 1.0
            w = sold_in_window / (sold_in_window + 15)
            level = w * level + (1 - w) * article_level[art] * share
            info.update(article_level=article_level[art], size_share=share, own_weight=w)
        future = [level * idx[(this_week + timedelta(weeks=j)).isocalendar()[1]] * (1 + growth) ** (j + lw / 2) for j in range(HORIZON)]
        resid = []
        for i in range(WEEKS - 12, WEEKS):
            v = deprice(s, i)
            if v is not None:
                resid.append(v - level * idx[h.weeks[i].isocalendar()[1]])
        sigma = math.sqrt(sum(r * r for r in resid) / len(resid)) if resid else math.sqrt(max(level, 0.1))
        info.update(level=level, season_now=idx[this_week.isocalendar()[1]], season_peak_week=max(idx, key=idx.get),
                    growth=growth, sigma=sigma, recent=[None if v is None else round(v, 1) for v in adj[s][-lw:]],
                    instock_recent=[h.instock[s][i] for i in range(WEEKS - lw, WEEKS)])
        out[s] = Forecast(future, info)
    return out


def estimate_elasticity(h: History, skus: list[str], adj, disc, idx) -> float:
    """How strongly discounts lift sales for a product kind: slope of log(sales vs normal) on log(price ratio).
    Normal = the item's median de-seasonalised sales. Clipped to 0..3; 0 if there were too few discount weeks."""
    xs, ys = [], []
    for s in skus:
        norm = [adj[s][i] / idx[h.weeks[i].isocalendar()[1]] for i in range(WEEKS) if adj[s][i] and disc[s][i] >= 0.97]
        if len(norm) < 8:
            continue
        base = sorted(norm)[len(norm) // 2]
        if base <= 0:
            continue
        for i in range(WEEKS):
            v, r = adj[s][i], disc[s][i]
            if v and r < 0.97:
                xs.append(-math.log(r))
                ys.append(math.log(v / idx[h.weeks[i].isocalendar()[1]] / base))
    if len(xs) < 10:
        return 0.0
    slope = sum(x * y for x, y in zip(xs, ys)) / sum(x * x for x in xs)    # through the origin
    return max(0.0, min(3.0, slope))


def forecast_v1(h: History, params: dict[str, dict] | None = None) -> dict[str, Forecast]:
    """The first version, kept for comparison: raw sales, no stock / price / size adjustments."""
    return forecast_stat(h, params, use_stock=False, use_price=False, use_hierarchy=False)


# ---------------------------------------------------------------- simple baselines (for honest comparison)

def forecast_naive(h: History, params=None) -> dict[str, Forecast]:
    """Average of the last 4 weeks, flat."""
    return {s: Forecast([sum(v[-4:]) / 4] * HORIZON, {}) for s, v in h.sales.items()}


def forecast_seasonal_naive(h: History, params=None) -> dict[str, Forecast]:
    """Same weeks last year, scaled by how the last 8 weeks compare with the same 8 weeks a year ago."""
    out = {}
    for s, v in h.sales.items():
        ly = v[-52:] + v[-52:]
        recent, ly_recent = sum(v[-8:]), sum(v[-60:-52])
        scale = recent / ly_recent if ly_recent > 0 else 1.0
        out[s] = Forecast([ly[j] * scale for j in range(HORIZON)] if ly_recent > 0 else [recent / 8] * HORIZON, {})
    return out


MODELS = {"v1": forecast_v1, "stat": forecast_stat, "naive": forecast_naive, "seasonal_naive": forecast_seasonal_naive}
