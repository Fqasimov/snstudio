"""CatBoost correction of the statistical forecast.

The statistical model gives a base forecast; CatBoost learns, from the brand's own history, by how
much that base forecast tends to be off in a given situation, and multiplies it by a correction factor.
Situations it can learn: the season arriving earlier or later than usual, recent momentum, marketplace
promotions, an item that was recently sold out or discounted, a new product, a size that sells
differently from its article.

Training rows: the statistical forecast replayed at past dates (every 2 weeks), one row per item and
week ahead (1-8), with what actually sold. Only weeks where the item was in stock are used.
The model only ever learns from dates whose outcome was known at the time it is used.
"""

from __future__ import annotations

import math
import os
import tempfile
from datetime import date, timedelta

import numpy as np

from . import evaluate, model as M

HORIZON = 8
STEP_WEEKS = 2
MIN_HISTORY_WEEKS = 26
FACTOR_LIMITS = (0.5, 2.0)          # a correction never more than halves or doubles the base forecast
CAT = ["kind", "size"]
FEATURES = ["kind", "size", "h", "woy_target", "woy_origin", "log_base", "log_season_step", "momentum",
            "instock_4w", "price_ratio", "age_weeks", "own_weight", "size_share", "promo_target", "log_last_year", "growth"]


def promo_week(week: date) -> float:
    """Marketplace-wide promotions known in advance: 11.11, Black Friday week, New Year gifts."""
    days = [week + timedelta(days=k) for k in range(7)]
    bf = lambda y: date(y, 11, 30) - timedelta(days=(date(y, 11, 30).weekday() - 4) % 7)
    if any(d.month == 11 and 8 <= d.day <= 12 for d in days):
        return 1.0
    if any(abs((d - bf(d.year)).days) <= 3 for d in days):
        return 1.0
    if any(d.month == 12 and 15 <= d.day <= 28 for d in days):
        return 0.5
    return 0.0


def _features(h: M.History, s: str, f: M.Forecast, j: int) -> dict:
    W = M.WEEKS
    adj = M.adjusted_sales(h, s, True)
    vals2 = [v for v in adj[-2:] if v is not None]
    vals8 = [v for v in adj[-8:] if v is not None]
    momentum = (sum(vals2) / len(vals2) + 0.5) / (sum(vals8) / len(vals8) + 0.5) if vals2 and vals8 else 1.0
    days4 = [d for d in h.instock[s][-4:] if d is not None]
    reg = M.regular_price(h.price[s])
    last_price = next((p for p in reversed(h.price[s]) if p), None)
    first = next((i for i, (v, d) in enumerate(zip(h.sales[s], h.instock[s])) if v or d), W)
    target_week = M.week_start(h.cutoff) + timedelta(weeks=j)
    ly_i = W + j - 52
    ly = h.sales[s][ly_i] if 0 <= ly_i < W and ly_i >= first else None
    base = max(f.weekly[j], 0.01)
    growth = f.info.get("growth", 0.0)
    return {
        "kind": h.products[s]["kind"], "size": h.products[s]["size"] or "", "h": j + 1,
        "woy_target": target_week.isocalendar()[1], "woy_origin": M.week_start(h.cutoff).isocalendar()[1],
        "log_base": math.log(base), "log_season_step": math.log(base / max(f.weekly[0], 0.01)),
        "momentum": math.log(momentum), "instock_4w": (sum(days4) / (7 * len(days4))) if days4 else np.nan,
        "price_ratio": (last_price / reg) if (reg and last_price) else np.nan, "age_weeks": W - first,
        "own_weight": f.info.get("own_weight", np.nan), "size_share": f.info.get("size_share", np.nan),
        "promo_target": promo_week(target_week),
        "log_last_year": math.log((ly * (1 + growth) ** 52 + 0.5) / (base + 0.5)) if ly is not None else np.nan,
        "growth": growth * 52,
    }


def build_rows(con, today: date, params: dict, origin_list: list[date] | None = None) -> list[dict]:
    """Replay the statistical forecast at past dates and pair each week ahead with what sold."""
    full = M.load_history(con, today)
    pos = {w: i for i, w in enumerate(full.weeks)}
    first_data = next((full.weeks[i] for i in range(M.WEEKS) if any(full.sales[s][i] for s in full.sales)), full.weeks[0])
    last = M.week_start(today) - timedelta(weeks=HORIZON)
    if origin_list is None:
        origin_list, o = [], last
        while o >= first_data + timedelta(weeks=MIN_HISTORY_WEEKS):
            origin_list.append(o)
            o -= timedelta(weeks=STEP_WEEKS)
    rows = []
    for o in sorted(origin_list):
        h = M.load_history(con, o)
        fc = M.forecast_stat(h, params)
        start = pos.get(M.week_start(o))
        if start is None:
            continue
        for s, f in fc.items():
            for j in range(HORIZON):
                i = start + j
                if i >= M.WEEKS:
                    break
                d = full.instock[s][i]
                if d is not None and d < evaluate.FULL_WEEK_DAYS:
                    continue
                rows.append({**_features(h, s, f, j), "origin": o, "sku": s, "j": j,
                             "base": max(f.weekly[j], 0.01), "actual": full.sales[s][i]})
    return rows


def _fit(rows: list[dict]):
    from catboost import CatBoostRegressor, Pool
    X = [[r[c] for c in FEATURES] for r in rows]
    pool = Pool(X, label=[r["actual"] for r in rows], cat_features=[FEATURES.index(c) for c in CAT],
                baseline=[math.log(r["base"]) for r in rows], feature_names=FEATURES)
    m = CatBoostRegressor(loss_function="Poisson", iterations=400, depth=5, learning_rate=0.05, l2_leaf_reg=6,
                          random_seed=7, verbose=False, allow_writing_files=False, thread_count=4)
    m.fit(pool)
    return m


def _factors(m, rows: list[dict]) -> list[float]:
    from catboost import Pool
    if not rows:
        return []
    X = [[r[c] for c in FEATURES] for r in rows]
    raw = m.predict(Pool(X, cat_features=[FEATURES.index(c) for c in CAT], feature_names=FEATURES), prediction_type="RawFormulaVal")
    lo, hi = FACTOR_LIMITS
    return [min(hi, max(lo, math.exp(x))) for x in raw]


def select(con, today: date, chosen: dict[str, dict], train_dates: list[date], hold_dates: list[date], min_gain_pct: float) -> dict:
    """Compare statistical vs ML-corrected forecasts at the same replay dates as forecast.tune(),
    retraining CatBoost before each date on outcomes known by then. A kind switches to ML only if it wins
    on the older dates by min_gain_pct and is not worse on the held-out ones. Saves the final model."""
    rows = build_rows(con, today, chosen)
    by_origin: dict[date, list[dict]] = {}
    for r in rows:
        by_origin.setdefault(r["origin"], []).append(r)
    acc = {"stat": {}, "ml": {}}            # model -> (period, kind) -> [abs err, actual, bias]
    for o in train_dates + hold_dates:
        test = by_origin.get(o, [])
        known = [r for r in rows if r["origin"] + timedelta(weeks=HORIZON) <= o]
        if not test or len(known) < 2000:
            continue
        m = _fit(known)
        for r, k in zip(test, _factors(m, test)):
            r["ml"] = r["base"] * k
        period = "train" if o in train_dates else "hold"
        totals: dict[tuple[str, str], list[float]] = {}
        for r in test:  # per item total over its in-stock weeks, as in evaluate.py
            t = totals.setdefault((r["sku"], r["kind"]), [0.0, 0.0, 0.0])
            t[0] += r["base"]
            t[1] += r["ml"]
            t[2] += r["actual"]
        for (_, kind), (b, mlv, a) in totals.items():
            for name, p in (("stat", b), ("ml", mlv)):
                x = acc[name].setdefault((period, kind), [0.0, 0.0, 0.0])
                x[0] += abs(p - a)
                x[1] += a
                x[2] += p - a
    wape = lambda x: 100 * x[0] / max(x[1], 1) if x else None
    report = {"kinds": {}}
    for kind in chosen:
        s_tr, m_tr = acc["stat"].get(("train", kind)), acc["ml"].get(("train", kind))
        s_ho, m_ho = acc["stat"].get(("hold", kind)), acc["ml"].get(("hold", kind))
        if not (s_tr and m_tr and s_ho and m_ho):
            continue
        wins = wape(s_tr) - wape(m_tr) >= min_gain_pct and wape(m_ho) <= wape(s_ho)
        if wins:
            chosen[kind]["model"] = "ml"
        report["kinds"][kind] = {"stat_train": round(wape(s_tr), 1), "ml_train": round(wape(m_tr), 1),
                                 "stat_hold": round(wape(s_ho), 1), "ml_hold": round(wape(m_ho), 1), "uses_ml": wins}
    # held-out score of the final per-kind choice, in evaluate.py's format
    raw_kind = {}
    for kind in chosen:
        src = "ml" if chosen[kind]["model"] == "ml" else "stat"
        if ("hold", kind) in acc[src]:
            raw_kind[kind] = acc[src][("hold", kind)]
    tot = [sum(v[i] for v in raw_kind.values()) for i in range(3)]
    report["_hold_final"] = {"_raw_total_kind": raw_kind, "total": {"wape": round(wape(tot), 1), "bias": round(100 * tot[2] / max(tot[1], 1), 1)}}
    if any(p["model"] == "ml" for p in chosen.values()):
        save(con, _fit(rows), today)
    report["training_rows"] = len(rows)
    return report


def save(con, m, today: date) -> None:
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.cbm")
        m.save_model(path)
        data = open(path, "rb").read()
    con.execute("INSERT OR REPLACE INTO ml_models VALUES (?,?,?)", ("correction", today.isoformat(), data))
    con.commit()


_cache: dict[bytes, object] = {}


def load(con):
    row = con.execute("SELECT data FROM ml_models WHERE name = 'correction'").fetchone()
    if not row:
        return None
    data = bytes(row["data"])
    key = data[:64] + len(data).to_bytes(8, "little")
    if key not in _cache:
        from catboost import CatBoostRegressor
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.cbm")
            open(path, "wb").write(data)
            m = CatBoostRegressor()
            m.load_model(path)
        _cache.clear()
        _cache[key] = m
    return _cache[key]


def correct(con, h: M.History, fc: dict[str, M.Forecast], kinds: set[str]) -> dict[str, M.Forecast]:
    """Apply the saved correction to the statistical forecasts of the given kinds (weeks 1-8; the
    correction fades out over weeks 9-16). Falls back to the statistical forecast without a model."""
    m = load(con)
    if m is None:
        return {}
    skus = [s for s in fc if h.products[s]["kind"] in kinds]
    rows = [_features(h, s, fc[s], j) for s in skus for j in range(HORIZON)]
    factors = _factors(m, rows)
    out = {}
    for n, s in enumerate(skus):
        k = factors[n * HORIZON:(n + 1) * HORIZON]
        weekly = list(fc[s].weekly)
        for j in range(len(weekly)):
            if j < HORIZON:
                weekly[j] *= k[j]
            elif j < 2 * HORIZON:
                fade = (2 * HORIZON - j) / HORIZON
                weekly[j] *= 1 + (k[-1] - 1) * fade
        avg = sum(k[:4]) / 4
        out[s] = M.Forecast(weekly, {**fc[s].info, "ml_factor": avg, "sigma": fc[s].info.get("sigma", 0) * avg})
    return out
