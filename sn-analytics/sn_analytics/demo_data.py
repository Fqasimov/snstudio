"""Example data shaped like real marketplace data, on SN Studio's real product list.
Used until the API keys are connected, and by the tests. Numbers are invented.

The simulation deliberately includes what makes real forecasting hard:
- items sell out for days or weeks (sales stop although people still want them),
- discount campaigns that lift sales for a while,
- new products launched part-way through the history,
- a season that comes earlier or later each year (warm or cold autumn),
- Black Friday on a different date every year,
- noisy demand (more spread than a simple Poisson process).
"""

import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

MARKETPLACES = {
    # share of demand, commission rate, logistics per order, buyout rate
    "wb": (0.55, 0.245, 78.0, 0.52),
    "ozon": (0.30, 0.27, 95.0, 0.66),
    "lamoda": (0.15, 0.34, 0.0, 0.44),
}
PRICE_FACTOR = {"wb": 0.72, "ozon": 0.78, "lamoda": 0.9}   # marketplace price vs base price
DRESS_BUYOUT_WB = 0.40  # dresses come back more often on WB (size)
RETURN_DAYS = 10        # a returned item is back on the shelf after ~10 days

# Seasonality by product kind: (peak day-of-year, width in days, off-season floor)
SEASON = {
    "ПУХОВИК": (350, 55, 0.04),
    "КУРТКА": (300, 60, 0.15),
    "ЖАКЕТ": (270, 90, 0.45),
    "ПЛАТЬЕ": (150, 110, 0.55),
    "ПЛАТЬЕ-ПИДЖАК": (100, 100, 0.5),
    "ЮБКА": (130, 120, 0.6),
    "БРЮКИ": (280, 120, 0.6),
}
ELASTICITY = {"ПЛАТЬЕ": 2.2, "ПЛАТЬЕ-ПИДЖАК": 2.0, "ЮБКА": 2.0, "БРЮКИ": 1.8, "ЖАКЕТ": 1.6, "КУРТКА": 1.3, "ПУХОВИК": 1.2}
LEAD_TIME_DAYS = {"ПУХОВИК": 45, "КУРТКА": 40}  # others: 28
MIN_BATCH = {"ПУХОВИК": 20, "КУРТКА": 20}       # others: 10


def season_factor(kind: str, d: date, shift: int = 0) -> float:
    peak, width, floor = SEASON.get(kind, (180, 365, 1.0))
    doy = d.timetuple().tm_yday
    dist = min(abs(doy - peak - shift), 365 - abs(doy - peak - shift))
    return floor + (1 - floor) * math.exp(-((dist / width) ** 2))


def black_friday(year: int) -> date:
    d = date(year, 11, 30)
    return d - timedelta(days=(d.weekday() - 4) % 7)


def promo_factor(d: date) -> float:
    """Marketplace-wide sales: 11.11, Black Friday (last Friday of November ±3 days), New Year gifts."""
    if d.month == 11 and 8 <= d.day <= 12:
        return 1.6
    if abs((d - black_friday(d.year)).days) <= 3:
        return 1.5
    if d.month == 12 and 15 <= d.day <= 28:
        return 1.25
    return 1.0


def poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    l, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= l:
            return k
        k += 1


def load_products() -> list[dict]:
    raw = json.loads((Path(__file__).parent / "products.json").read_text())
    return [dict(sku=s, article=s.split("-")[0], name=n, color=c, size=z, price=p, kind=k or "ДРУГОЕ")
            for s, n, c, z, p, k in raw]


def fill(con, today: date = date(2026, 11, 28), days: int = 730, seed: int = 7) -> None:
    rng = random.Random(seed)
    products = load_products()
    for t in ("products", "sales_daily", "stock", "incoming", "supply_terms", "sync_log", "stock_daily", "price_daily", "forecast_params", "ml_models"):
        con.execute(f"DELETE FROM {t}")

    start = today - timedelta(days=days)
    articles = sorted({p["article"] for p in products})
    launch = {a: (start + timedelta(days=rng.randint(200, 600)) if rng.random() < 0.2 else start) for a in articles}
    season_shift = {y: rng.randint(-14, 14) for y in range(start.year, today.year + 2)}   # warm / cold autumn
    campaigns: dict[str, list[tuple[date, date, float]]] = {}
    for a in articles:
        d, out = start, []
        while d < today:
            if rng.random() < 0.06:
                length = rng.randint(7, 14)
                out.append((d, d + timedelta(days=length), rng.choice([0.1, 0.15, 0.2, 0.3])))
                d += timedelta(days=length + 21)
            else:
                d += timedelta(days=7)
        campaigns[a] = out

    for i, p in enumerate(products):
        p["pop"] = rng.random() ** 2.2 * 1.6 + 0.05
        # a few products have no cost price yet - the checks should notice
        p["cost"] = None if i % 37 == 5 else round(p["price"] * (0.3 + rng.random() * 0.1), -1)
        con.execute("INSERT INTO products VALUES (?,?,?,?,?,?,?,?)",
                    (p["sku"], p["article"], p["name"], p["kind"], p["color"], p["size"], p["price"], p["cost"]))

    def expected(p, d):  # what demand "should" be on day d, without noise or discounts
        growth = 0.7 + 0.3 * (d - start).days / days
        return p["pop"] * 4.5 * growth * promo_factor(d) * season_factor(p["kind"], d, season_shift[d.year])

    sales, stock_rows, price_rows = [], [], []
    for p in products:
        lead = LEAD_TIME_DAYS.get(p["kind"], 28)
        born = launch[p["article"]]
        stock = round(sum(expected(p, born + timedelta(days=k)) for k in range(56)) * 0.6)  # first batch
        on_order: list[tuple[date, int]] = []
        returns: list[tuple[date, int]] = []
        elasticity = ELASTICITY.get(p["kind"], 1.5)
        for back in range(days, 0, -1):
            d = today - timedelta(days=back)
            if d < born:
                continue
            # arrivals and returns
            stock += sum(q for t, q in on_order if t == d) + sum(q for t, q in returns if t == d)
            on_order = [(t, q) for t, q in on_order if t > d]
            returns = [(t, q) for t, q in returns if t > d]
            # the brand reviews stock every two weeks, sometimes late or too cautious
            if d.weekday() == 0 and (d - born).days % 14 < 7 and rng.random() > 0.12:
                horizon = sum(expected(p, d + timedelta(days=k)) for k in range(lead + 21)) * 0.55
                if stock + sum(q for _, q in on_order) < horizon * rng.uniform(0.6, 1.3):
                    qty = round(sum(expected(p, d + timedelta(days=lead + k)) for k in range(42)) * 0.55 * rng.uniform(0.7, 1.3))
                    if qty >= 5:
                        on_order.append((d + timedelta(days=round(lead * rng.uniform(0.9, 1.4))), qty))
            disc = next((x for a, b, x in campaigns[p["article"]] if a <= d < b), 0.0)
            price_rows.append((d.isoformat(), p["sku"], round(p["price"] * PRICE_FACTOR["wb"] * (1 - disc))))
            weekday = [1.15, 0.95, 0.92, 0.95, 1.0, 1.08, 1.2][d.weekday()]
            lam = expected(p, d) * weekday * (1 / (1 - disc)) ** elasticity * rng.gammavariate(4, 0.25)
            want = poisson(rng, lam)
            sold_total = min(want, stock)          # cannot sell what is not on the shelf
            stock -= sold_total
            left = sold_total
            for j, (mp, (share, comm, logi, buyout)) in enumerate(MARKETPLACES.items()):
                o = left if j == len(MARKETPLACES) - 1 else sum(rng.random() < share / max(1e-9, 1 - sum(list(MARKETPLACES.values())[k][0] for k in range(j))) for _ in range(left))
                left -= o
                if not o:
                    continue
                b_rate = DRESS_BUYOUT_WB if mp == "wb" and p["kind"].startswith("ПЛАТЬЕ") else buyout
                b = sum(rng.random() < b_rate for _ in range(o))
                price = p["price"] * PRICE_FACTOR[mp] * (1 - disc)
                sales.append((d.isoformat(), mp, p["sku"], o, b, o - b, b * price, b * price * comm, o * logi))
                if o - b:
                    returns.append((d + timedelta(days=RETURN_DAYS), o - b))
            stock_rows.append((d.isoformat(), p["sku"], stock))
        p["final_stock"] = stock
        p["on_order"] = sum(q for _, q in on_order)

    con.executemany("INSERT INTO sales_daily VALUES (?,?,?,?,?,?,?,?,?)", sales)
    con.executemany("INSERT INTO stock_daily VALUES (?,?,?)", stock_rows)
    con.executemany("INSERT INTO price_daily VALUES (?,?,?)", price_rows)

    now = today.isoformat()
    for p in products:
        left = p["final_stock"]
        for j, (mp, (share, *_r)) in enumerate(MARKETPLACES.items()):
            q = left if j == len(MARKETPLACES) - 1 else round(p["final_stock"] * share)
            left -= q
            con.execute("INSERT INTO stock VALUES (?,?,?,?)", (mp, p["sku"], max(0, q), now))
        if p["on_order"]:
            con.execute("INSERT INTO incoming VALUES (?,?,?)", (p["sku"], p["on_order"], (today + timedelta(days=12)).isoformat()))

    for kind in {p["kind"] for p in products}:
        con.execute("INSERT INTO supply_terms VALUES (?,?,?)", (kind, LEAD_TIME_DAYS.get(kind, 28), MIN_BATCH.get(kind, 10)))
    for mp in MARKETPLACES:
        con.execute("INSERT INTO sync_log VALUES (?,?,?,?)", (mp, now + "T09:00:00", 1, None))
    con.execute("INSERT INTO sync_log VALUES (?,?,?,?)", ("lamoda", now + "T10:00:00", 0, "401 Unauthorized: ключ API отозван"))
    con.commit()
