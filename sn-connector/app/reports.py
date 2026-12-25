"""Summaries computed from cached WB rows. Pure functions: easy to test and to check by hand.

Field names (WB statistics API): sales — date, supplierArticle, techSize, saleID ("S…" sale,
"R…" return), forPay, priceWithDisc, regionName; orders — date, supplierArticle, techSize,
isCancel, priceWithDisc; stocks — supplierArticle, techSize, warehouseName, quantity,
inWayToClient, inWayFromClient; report — sale_dt, sa_name, ts_name, doc_type_name, quantity,
retail_price_withdisc_rub, ppvz_for_pay, delivery_rub, storage_fee, penalty.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta


def _day(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")[:19]).date()
    except ValueError:
        return None


def _key(row: dict, art: str = "supplierArticle", size: str = "techSize") -> str:
    a, z = str(row.get(art) or "?"), str(row.get(size) or "")
    return f"{a}-{z}" if z and z != "0" else a


def _match(key: str, article: str | None) -> bool:
    return not article or key.lower().startswith(article.lower())


def sales_summary(rows: list[dict], days: int, today: date, article: str | None = None, top: int = 15) -> dict:
    start = today - timedelta(days=days)
    prev_start = start - timedelta(days=days)
    cur = defaultdict(lambda: {"sold": 0, "returns": 0, "to_pay_rub": 0.0, "revenue_rub": 0.0})
    prev_sold = prev_pay = 0
    for r in rows:
        d, k = _day(r.get("date")), _key(r)
        if not d or not _match(k, article):
            continue
        is_sale = str(r.get("saleID", "")).startswith("S")
        if start <= d < today:
            a = cur[k]
            if is_sale:
                a["sold"] += 1
                a["to_pay_rub"] += float(r.get("forPay") or 0)
                a["revenue_rub"] += float(r.get("priceWithDisc") or 0)
            else:
                a["returns"] += 1
        elif prev_start <= d < start and is_sale:
            prev_sold += 1
            prev_pay += float(r.get("forPay") or 0)
    sold = sum(v["sold"] for v in cur.values())
    pay = sum(v["to_pay_rub"] for v in cur.values())
    items = sorted(cur.items(), key=lambda kv: -kv[1]["to_pay_rub"])
    return {
        "period": f"{start.isoformat()} — {(today - timedelta(days=1)).isoformat()}",
        "sold": sold, "returns": sum(v["returns"] for v in cur.values()),
        "revenue_rub": round(sum(v["revenue_rub"] for v in cur.values())), "to_pay_rub": round(pay),
        "previous_period": {"sold": prev_sold, "to_pay_rub": round(prev_pay)},
        "change_pct": {"sold": round(100 * (sold - prev_sold) / prev_sold, 1) if prev_sold else None,
                       "to_pay_rub": round(100 * (pay - prev_pay) / prev_pay, 1) if prev_pay else None},
        "top_items": [{"item": k, **{kk: round(vv) if isinstance(vv, float) else vv for kk, vv in v.items()}} for k, v in items[:top]],
        "items_total": len(items),
    }


def orders_summary(rows: list[dict], days: int, today: date, article: str | None = None, top: int = 15) -> dict:
    start = today - timedelta(days=days)
    by_day: dict[str, int] = defaultdict(int)
    by_item: dict[str, int] = defaultdict(int)
    cancelled = 0
    for r in rows:
        d, k = _day(r.get("date")), _key(r)
        if not d or not (start <= d < today) or not _match(k, article):
            continue
        if r.get("isCancel"):
            cancelled += 1
            continue
        by_day[d.isoformat()] += 1
        by_item[k] += 1
    weeks: dict[str, int] = defaultdict(int)
    for d, n in by_day.items():
        dd = date.fromisoformat(d)
        weeks[(dd - timedelta(days=dd.weekday())).isoformat()] += n
    return {
        "period": f"{start.isoformat()} — {(today - timedelta(days=1)).isoformat()}",
        "orders": sum(by_item.values()), "cancelled": cancelled,
        "by_week": dict(sorted(weeks.items())),
        "top_items": [{"item": k, "orders": n} for k, n in sorted(by_item.items(), key=lambda kv: -kv[1])[:top]],
    }


def stock_summary(stocks: list[dict], orders: list[dict], today: date, article: str | None = None, low_days: int | None = None) -> dict:
    """Stock per item, with days of cover from the last 28 days of orders."""
    qty: dict[str, dict] = defaultdict(lambda: {"in_stock": 0, "to_client": 0, "from_client": 0, "warehouses": {}})
    for r in stocks:
        k = _key(r)
        if not _match(k, article):
            continue
        q = int(r.get("quantity") or 0)
        a = qty[k]
        a["in_stock"] += q
        a["to_client"] += int(r.get("inWayToClient") or 0)
        a["from_client"] += int(r.get("inWayFromClient") or 0)
        if q:
            w = r.get("warehouseName") or "?"
            a["warehouses"][w] = a["warehouses"].get(w, 0) + q
    per_day: dict[str, float] = defaultdict(float)
    for r in orders:
        d = _day(r.get("date"))
        if d and today - timedelta(days=28) <= d < today and not r.get("isCancel"):
            per_day[_key(r)] += 1 / 28
    out = []
    for k, a in qty.items():
        rate = per_day.get(k, 0.0)
        cover = round(a["in_stock"] / rate) if rate else None
        out.append({"item": k, **a, "orders_per_day": round(rate, 2), "days_of_cover": cover})
    if low_days is not None:
        out = [x for x in out if x["days_of_cover"] is not None and x["days_of_cover"] <= low_days]
    out.sort(key=lambda x: (x["days_of_cover"] is None, x["days_of_cover"] or 0))
    return {"items": out, "total_in_stock": sum(x["in_stock"] for x in out),
            "note": "Дней запаса = остаток / средние заказы в день за 28 дней. Без заказов — не считается."}


def weekly_report(rows: list[dict], weeks: int, today: date) -> dict:
    """Totals per week from the sales report (отчёт о реализации)."""
    acc: dict[str, dict] = defaultdict(lambda: {"sold": 0, "returned": 0, "retail_rub": 0.0, "to_pay_rub": 0.0,
                                                "logistics_rub": 0.0, "storage_rub": 0.0, "penalties_rub": 0.0})
    start = today - timedelta(weeks=weeks)
    for r in rows:
        d = _day(r.get("sale_dt") or r.get("rr_dt"))
        if not d or d < start:
            continue
        a = acc[(d - timedelta(days=d.weekday())).isoformat()]
        doc = str(r.get("doc_type_name") or "").lower()
        q = int(r.get("quantity") or 0)
        sign = -1 if "возврат" in doc else 1
        if "продажа" in doc:
            a["sold"] += q
        elif "возврат" in doc:
            a["returned"] += q
        a["retail_rub"] += sign * float(r.get("retail_price_withdisc_rub") or 0)
        a["to_pay_rub"] += sign * float(r.get("ppvz_for_pay") or 0)
        a["logistics_rub"] += float(r.get("delivery_rub") or 0)
        a["storage_rub"] += float(r.get("storage_fee") or 0)
        a["penalties_rub"] += float(r.get("penalty") or 0)
    weeks_out = []
    for wk, a in sorted(acc.items()):
        net = a["to_pay_rub"] - a["logistics_rub"] - a["storage_rub"] - a["penalties_rub"]
        weeks_out.append({"week_from": wk, **{k: round(v) if isinstance(v, float) else v for k, v in a.items()}, "net_payout_rub": round(net)})
    return {"weeks": weeks_out,
            "note": "К выплате = к перечислению продавцу − логистика − хранение − штрафы. Сверьте с отчётом в кабинете WB."}
