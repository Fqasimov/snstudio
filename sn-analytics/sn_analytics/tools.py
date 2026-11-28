"""Functions the assistant can call. Each returns plain JSON-able data computed from the database.
The assistant never sees raw tables and never computes business numbers itself."""

from __future__ import annotations

from datetime import date, timedelta

from . import checks, forecast

MP_NAMES = {"wb": "Wildberries", "ozon": "Ozon", "lamoda": "Lamoda"}
STATUS_RU = {"urgent": "срочно: закончится раньше, чем придёт новая партия", "order": "заказать в ближайшие 2 недели",
             "ok": "запаса хватает", "excess": "избыток", "low_demand": "продаётся слишком медленно для минимальной партии",
             "no_sales": "нет продаж"}


def _mp_filter(marketplace: str | None) -> tuple[str, tuple]:
    if marketplace and marketplace != "all":
        return " AND marketplace = ?", (marketplace,)
    return "", ()


def _totals(con, start: date, end: date, marketplace: str | None) -> dict:
    w, a = _mp_filter(marketplace)
    r = con.execute(f"""SELECT SUM(ordered) o, SUM(bought) b, SUM(returned) r, SUM(revenue) rev, SUM(commission) c,
                SUM(logistics) l, SUM(s.bought * COALESCE(p.cost, 0)) cost
                FROM sales_daily s JOIN products p USING (sku) WHERE date >= ? AND date < ?{w}""",
                    (start.isoformat(), end.isoformat(), *a)).fetchone()
    o, b, rev = r["o"] or 0, r["b"] or 0, r["rev"] or 0
    payout = rev - (r["c"] or 0) - (r["l"] or 0)
    return {"orders": o, "bought": b, "returns": r["r"] or 0, "buyout_pct": round(100 * b / o, 1) if o else 0,
            "revenue": round(rev), "commission": round(r["c"] or 0), "logistics": round(r["l"] or 0),
            "payout": round(payout), "cost_of_goods": round(r["cost"] or 0), "profit": round(payout - (r["cost"] or 0)),
            "avg_check": round(rev / b) if b else 0}


def sales_summary(con, today: date, days: int = 30, marketplace: str | None = None) -> dict:
    """Totals for the last `days` days and the same-length period before, with % change."""
    cur = _totals(con, today - timedelta(days=days), today, marketplace)
    prev = _totals(con, today - timedelta(days=2 * days), today - timedelta(days=days), marketplace)
    change = {k: round(100 * (cur[k] - prev[k]) / prev[k], 1) for k in cur if isinstance(cur[k], (int, float)) and prev.get(k)}
    return {"period": f"{(today - timedelta(days=days)).isoformat()} — {(today - timedelta(days=1)).isoformat()}",
            "marketplace": MP_NAMES.get(marketplace or "", "все площадки"), "current": cur, "previous": prev, "change_pct": change,
            "note": "Прибыль = к перечислению − себестоимость. Хранение и реклама не учтены, если их нет в данных."}


def orders_trend(con, today: date, weeks: int = 8, marketplace: str | None = None) -> dict:
    """Orders per week per marketplace with week-over-week growth."""
    w, a = _mp_filter(marketplace)
    end = forecast.week_start(today)
    out = []
    for k in range(weeks, 0, -1):
        s, e = end - timedelta(weeks=k), end - timedelta(weeks=k - 1)
        rows = con.execute(f"SELECT marketplace, SUM(ordered) o FROM sales_daily WHERE date >= ? AND date < ?{w} GROUP BY marketplace",
                           (s.isoformat(), e.isoformat(), *a))
        by = {MP_NAMES[r["marketplace"]]: r["o"] for r in rows}
        out.append({"week": f"{s.isoformat()} — {(e - timedelta(days=1)).isoformat()}", "by_marketplace": by, "total": sum(by.values())})
    for i in range(1, len(out)):
        p = out[i - 1]["total"]
        out[i]["growth_pct"] = round(100 * (out[i]["total"] - p) / p, 1) if p else None
    first, last = out[0]["total"], out[-1]["total"]
    return {"weeks": out, "growth_over_period_pct": round(100 * (last - first) / first, 1) if first else None}


def top_products(con, today: date, days: int = 30, by: str = "revenue", limit: int = 10, marketplace: str | None = None) -> list[dict]:
    """Best (or, with by='-profit', worst) products. by: revenue | bought | profit | returns | -profit."""
    w, a = _mp_filter(marketplace)
    col = {"revenue": "rev", "bought": "b", "profit": "profit", "returns": "r", "-profit": "profit"}.get(by, "rev")
    direction = "ASC" if by.startswith("-") else "DESC"
    rows = con.execute(f"""SELECT sku, p.name, p.color, SUM(ordered) o, SUM(bought) b, SUM(returned) r, SUM(revenue) rev,
            SUM(revenue - commission - logistics - bought * COALESCE(p.cost, 0)) profit
            FROM sales_daily s JOIN products p USING (sku) WHERE date >= ?{w}
            GROUP BY sku ORDER BY {col} {direction} LIMIT ?""", ((today - timedelta(days=days)).isoformat(), *a, min(limit, 50)))
    return [{"sku": r["sku"], "name": r["name"], "color": r["color"], "orders": r["o"], "bought": r["b"], "returns": r["r"],
             "buyout_pct": round(100 * r["b"] / r["o"], 1) if r["o"] else 0, "revenue": round(r["rev"]), "profit": round(r["profit"])}
            for r in rows]


def purchase_plan(con, today: date, kind: str | None = None, status: str | None = None, sku: str | None = None, limit: int = 30) -> dict:
    """What to order, how many and by when. Filter by kind (e.g. ПУХОВИК), status or one sku."""
    plans = forecast.plan(con, today, sku=sku)
    if kind:
        plans = [p for p in plans if p.kind.upper() == kind.upper()]
    if status:
        plans = [p for p in plans if p.status == status]
    items = []
    for p in plans[:min(limit, 100)]:
        d = p.as_dict()
        d["status_text"] = STATUS_RU[p.status]
        d["weekly_next"] = d["weekly_next"][:8]
        if not sku:
            d.pop("why")
        items.append(d)
    return {"as_of": today.isoformat(), "count": len(plans), "total_to_order": sum(p.order_qty for p in plans), "items": items,
            "method": "Прогноз = текущий уровень продаж × сезонность вида товара (по истории за 2 года) × рост бренда. "
                      "Заказ = спрос за 4 недели после прихода партии + страховой запас − то, что останется к приходу. "
                      "Округляется до минимальной партии."}


def best_months(con, kind: str | None = None) -> dict:
    rows = forecast.best_months(con, kind)
    by_kind: dict[str, list] = {}
    for r in rows:
        by_kind.setdefault(r["kind"], []).append(r)
    return {k: sorted(v, key=lambda r: -r["avg_profit"]) for k, v in by_kind.items()}


def data_checks(con, today: date) -> list[dict]:
    return checks.run(con, today)


def forecast_accuracy(con, today: date) -> dict:
    return forecast.backtest(con, today)


def set_supply_terms(con, today: date, kind: str, lead_time_days: int | None = None, min_batch: int | None = None) -> dict:
    """Change production lead time / minimum batch for a product kind. Requires confirmation in the app."""
    row = con.execute("SELECT * FROM supply_terms WHERE kind = ?", (kind.upper(),)).fetchone()
    if not row:
        return {"error": f"Нет вида товара {kind}. Есть: " + ", ".join(r["kind"] for r in con.execute("SELECT kind FROM supply_terms"))}
    con.execute("UPDATE supply_terms SET lead_time_days = COALESCE(?, lead_time_days), min_batch = COALESCE(?, min_batch) WHERE kind = ?",
                (lead_time_days, min_batch, kind.upper()))
    con.commit()
    return {"ok": True, "kind": kind.upper(), **dict(con.execute("SELECT lead_time_days, min_batch FROM supply_terms WHERE kind = ?", (kind.upper(),)).fetchone())}


# JSON Schemas for the model. Descriptions are in Russian: the model answers in Russian.
MP = {"type": "string", "enum": ["all", "wb", "ozon", "lamoda"], "description": "Площадка: all — все, wb, ozon, lamoda"}
SCHEMAS = {
    "sales_summary": ("Итоги продаж за период и сравнение с предыдущим таким же периодом: заказы, выкупы, % выкупа, выручка, "
                      "комиссия, логистика, к перечислению, прибыль, средний чек.",
                      {"days": {"type": "integer", "description": "Длина периода в днях, по умолчанию 30"}, "marketplace": MP}, []),
    "orders_trend": ("Заказы по неделям и по площадкам с ростом к прошлой неделе. Отвечает на вопрос «растут ли заказы».",
                     {"weeks": {"type": "integer", "description": "Сколько недель, по умолчанию 8"}, "marketplace": MP}, []),
    "top_products": ("Лучшие или худшие товары за период.",
                     {"days": {"type": "integer"}, "by": {"type": "string", "enum": ["revenue", "bought", "profit", "returns", "-profit"],
                      "description": "revenue/bought/profit — лучшие; returns — больше всего возвратов; -profit — самые убыточные"},
                      "limit": {"type": "integer"}, "marketplace": MP}, []),
    "purchase_plan": ("План закупки: сколько заказать на производстве, до какой даты, когда закончится товар. "
                      "С sku — подробный расчёт «почему» по одному артикулу-размеру.",
                      {"kind": {"type": "string", "description": "Вид товара: ПУХОВИК, ПЛАТЬЕ, ЖАКЕТ, БРЮКИ, ЮБКА, КУРТКА, ПЛАТЬЕ-ПИДЖАК"},
                       "status": {"type": "string", "enum": ["urgent", "order", "ok", "excess", "low_demand", "no_sales"]},
                       "sku": {"type": "string", "description": "Артикул-размер, например 1030100168-M"}, "limit": {"type": "integer"}}, []),
    "best_months": ("В какие месяцы каждый вид товара приносит больше всего прибыли (среднее по годам).",
                    {"kind": {"type": "string"}}, []),
    "data_checks": ("Проверка данных и самой системы: ошибки загрузки с площадок, товары без себестоимости, закончившиеся "
                    "ходовые товары, рост возвратов, точность наших прогнозов.", {}, []),
    "forecast_accuracy": ("Насколько точен был прогноз 4 недели назад по сравнению с фактом.", {}, []),
    "set_supply_terms": ("Изменить срок производства и доставки или минимальную партию для вида товара. "
                         "Вызывать только если руководитель прямо попросил изменить и подтвердил новые значения.",
                         {"kind": {"type": "string"}, "lead_time_days": {"type": "integer"}, "min_batch": {"type": "integer"}}, ["kind"]),
}
FUNCS = {"sales_summary": sales_summary, "orders_trend": orders_trend, "top_products": top_products,
         "purchase_plan": purchase_plan, "best_months": lambda con, today, **kw: best_months(con, **kw),
         "data_checks": data_checks, "forecast_accuracy": forecast_accuracy, "set_supply_terms": set_supply_terms}
WRITE_TOOLS = {"set_supply_terms"}


def openai_style_tools() -> list[dict]:
    return [{"type": "function", "function": {"name": n, "description": d,
             "parameters": {"type": "object", "properties": props, "required": req}}}
            for n, (d, props, req) in SCHEMAS.items()]


def call(con, today: date, name: str, args: dict):
    if name not in FUNCS:
        return {"error": f"Нет такой функции: {name}"}
    allowed = set(SCHEMAS[name][1])
    args = {k: v for k, v in (args or {}).items() if k in allowed and v is not None}
    try:
        return FUNCS[name](con, today, **args)
    except Exception as e:  # tool errors go back to the model, not up the stack
        return {"error": f"{type(e).__name__}: {e}"}
