"""Example data shaped like real marketplace data, on SN Studio's real product list.
Used until the API keys are connected, and by the tests. Numbers are invented."""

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
DRESS_BUYOUT_WB = 0.40  # dresses come back more often on WB (size)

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
LEAD_TIME_DAYS = {"ПУХОВИК": 45, "КУРТКА": 40}  # others: 28
MIN_BATCH = {"ПУХОВИК": 20, "КУРТКА": 20}       # others: 10


def season_factor(kind: str, d: date) -> float:
    peak, width, floor = SEASON.get(kind, (180, 365, 1.0))
    doy = d.timetuple().tm_yday
    dist = min(abs(doy - peak), 365 - abs(doy - peak))
    return floor + (1 - floor) * math.exp(-((dist / width) ** 2))


def promo_factor(d: date) -> float:
    if d.month == 11 and 8 <= d.day <= 12:  # 11.11
        return 1.6
    if d.month == 11 and d.day >= 24:       # «чёрная пятница»
        return 1.5
    if d.month == 12 and 15 <= d.day <= 28:  # подарки к Новому году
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
    con.execute("DELETE FROM products"); con.execute("DELETE FROM sales_daily"); con.execute("DELETE FROM stock")
    con.execute("DELETE FROM incoming"); con.execute("DELETE FROM supply_terms"); con.execute("DELETE FROM sync_log")

    for i, p in enumerate(products):
        p["pop"] = rng.random() ** 2.2 * 1.6 + 0.05
        # a few products have no cost price yet - the checks should notice
        p["cost"] = None if i % 37 == 5 else round(p["price"] * (0.3 + rng.random() * 0.1), -1)
        con.execute("INSERT INTO products VALUES (?,?,?,?,?,?,?,?)",
                    (p["sku"], p["article"], p["name"], p["kind"], p["color"], p["size"], p["price"], p["cost"]))

    rows = []
    for back in range(days, 0, -1):
        d = today - timedelta(days=back)
        growth = 0.7 + 0.3 * (days - back) / days            # the brand grows ~40% over two years
        weekday = [1.15, 0.95, 0.92, 0.95, 1.0, 1.08, 1.2][d.weekday()]
        for p in products:
            base = p["pop"] * 4.5 * growth * weekday * promo_factor(d) * season_factor(p["kind"], d)
            for mp, (share, comm, logi, buyout) in MARKETPLACES.items():
                o = poisson(rng, base * share)
                if not o:
                    continue
                b_rate = DRESS_BUYOUT_WB if mp == "wb" and p["kind"].startswith("ПЛАТЬЕ") else buyout
                b = sum(rng.random() < b_rate for _ in range(o))
                price = p["price"] * {"wb": 0.72, "ozon": 0.78, "lamoda": 0.9}[mp]
                rows.append((d.isoformat(), mp, p["sku"], o, b, o - b, b * price, b * price * comm, o * logi))
    con.executemany("INSERT INTO sales_daily VALUES (?,?,?,?,?,?,?,?,?)", rows)

    now = today.isoformat()
    for p in products:
        for mp, (share, *_rest) in MARKETPLACES.items():
            qty = max(0, poisson(rng, p["pop"] * 200 * share * (0.4 if p["kind"] == "ПУХОВИК" else 1)) - (120 if rng.random() < 0.15 else 0))
            con.execute("INSERT INTO stock VALUES (?,?,?,?)", (mp, p["sku"], qty, now))
    # one batch of puffers already in production
    con.execute("INSERT INTO incoming VALUES (?,?,?)", ("1030100168-M", 60, (today + timedelta(days=12)).isoformat()))

    for kind in {p["kind"] for p in products}:
        con.execute("INSERT INTO supply_terms VALUES (?,?,?)", (kind, LEAD_TIME_DAYS.get(kind, 28), MIN_BATCH.get(kind, 10)))
    for mp in MARKETPLACES:
        con.execute("INSERT INTO sync_log VALUES (?,?,?,?)", (mp, now + "T09:00:00", 1, None))
    con.execute("INSERT INTO sync_log VALUES (?,?,?,?)", ("lamoda", now + "T10:00:00", 0, "401 Unauthorized: ключ API отозван"))
    con.commit()
