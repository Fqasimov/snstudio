"""Self-checks: problems in the data or in our own forecasts that would make advice wrong."""

from datetime import date, datetime, timedelta

from . import forecast

NAMES = {"wb": "Wildberries", "ozon": "Ozon", "lamoda": "Lamoda"}


def run(con, today: date | None = None) -> list[dict]:
    today = today or date.today()
    issues: list[dict] = []

    def add(level: str, title: str, detail: str, items: list | None = None):
        issues.append({"level": level, "title": title, "detail": detail, "items": items or []})

    # 1. Marketplace sync
    for r in con.execute("SELECT marketplace, MAX(finished_at) t FROM sync_log GROUP BY marketplace"):
        last = con.execute("SELECT ok, message FROM sync_log WHERE marketplace=? AND finished_at=?", (r["marketplace"], r["t"])).fetchone()
        if not last["ok"]:
            add("critical", f"{NAMES.get(r['marketplace'], r['marketplace'])}: данные не обновляются", f"Последняя загрузка {r['t']} с ошибкой: {last['message']}")
        elif datetime.fromisoformat(r["t"]) < datetime.combine(today, datetime.min.time()) - timedelta(hours=24):
            add("warning", f"{NAMES.get(r['marketplace'], r['marketplace'])}: данные устарели", f"Последняя успешная загрузка {r['t']}")

    # 2. Missing cost price - profit and margin are wrong without it
    no_cost = [r["sku"] for r in con.execute("SELECT sku FROM products WHERE cost IS NULL OR cost <= 0")]
    if no_cost:
        add("warning", "Нет себестоимости", f"{len(no_cost)} товаров без себестоимости: прибыль по ним завышена.", no_cost)

    # 3. Sales of items that are not in the catalog
    unknown = [r["sku"] for r in con.execute("SELECT DISTINCT sku FROM sales_daily WHERE sku NOT IN (SELECT sku FROM products)")]
    if unknown:
        add("warning", "Продажи неизвестных артикулов", "Есть продажи артикулов, которых нет в каталоге.", unknown)

    # 4. Out of stock while it was selling - lost sales
    lost = []
    for p in forecast.plan(con, today):
        if p.stock + p.incoming == 0 and p.weekly_now >= 1:
            lost.append(f"{p.sku} (~{round(p.weekly_now)} шт/нед)")
    if lost:
        add("critical", "Закончились ходовые товары", "Товар продаётся, но его нет на складах — продажи теряются.", lost)

    # 5. Return rate jump: last 4 weeks vs the item's own previous 12 weeks
    cut = (today - timedelta(weeks=4)).isoformat()
    base = (today - timedelta(weeks=16)).isoformat()
    jumps = []
    for r in con.execute("""SELECT sku,
            SUM(CASE WHEN date >= ? THEN returned END) r_now, SUM(CASE WHEN date >= ? THEN ordered END) o_now,
            SUM(CASE WHEN date < ? THEN returned END) r_old, SUM(CASE WHEN date < ? THEN ordered END) o_old
            FROM sales_daily WHERE date >= ? GROUP BY sku""", (cut, cut, cut, cut, base)):
        if (r["o_now"] or 0) >= 15 and (r["o_old"] or 0) >= 15:
            now, old = r["r_now"] / r["o_now"], r["r_old"] / r["o_old"]
            if now - old >= 0.15:
                jumps.append(f"{r['sku']}: {round(old * 100)}% → {round(now * 100)}%")
    if jumps:
        add("warning", "Выросли возвраты", "Доля отказов и возвратов выросла на 15+ п.п. за последние 4 недели.", jumps)

    # 6. Our own forecast accuracy
    bt = forecast.backtest(con, today)
    level = "info" if bt["wape_pct"] < 25 else "warning"
    add(level, f"Точность прогноза: ошибка {bt['wape_pct']}%",
        f"Прогноз, сделанный 4 недели назад, против факта ({bt['from']} — {bt['to']}). Ниже 25% — хорошо для недельных продаж по размерам.",
        [f"{w['sku']}: прогноз {w['forecast']}, факт {w['actual']}" for w in bt["worst"][:5]])
    return issues
