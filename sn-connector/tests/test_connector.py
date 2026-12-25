import asyncio
import re
import importlib
import json
from datetime import date

import httpx
import pytest
import respx

from app import cache as cache_mod, reports, wb as wb_mod
from app.refresh import refresh_once

TODAY = date(2026, 12, 25)


def sale(d, art="1030100168", size="M", kind="S", pay=10000, price=19000):
    return {"date": f"{d}T12:00:00", "supplierArticle": art, "techSize": size, "saleID": f"{kind}123", "forPay": pay, "priceWithDisc": price}


def order(d, art="1030100168", size="M", cancel=False):
    return {"date": f"{d}T10:00:00", "supplierArticle": art, "techSize": size, "isCancel": cancel}


def test_sales_summary_counts_sales_returns_and_previous_period():
    rows = [sale("2026-12-20"), sale("2026-12-21"), sale("2026-12-22", kind="R", pay=0),
            sale("2026-12-12"), sale("2026-12-24", art="870100220")]
    r = reports.sales_summary(rows, 7, TODAY)
    assert r["sold"] == 3 and r["returns"] == 1 and r["to_pay_rub"] == 30000
    assert r["previous_period"]["sold"] == 1 and r["change_pct"]["sold"] == 200.0
    assert r["top_items"][0]["item"] == "1030100168-M"
    assert reports.sales_summary(rows, 7, TODAY, article="8701")["sold"] == 1


def test_today_is_excluded_as_incomplete():
    assert reports.sales_summary([sale("2026-12-25")], 7, TODAY)["sold"] == 0


def test_orders_by_week_and_cancellations():
    rows = [order("2026-12-14"), order("2026-12-15"), order("2026-12-22"), order("2026-12-23", cancel=True)]
    r = reports.orders_summary(rows, 28, TODAY)
    assert r["orders"] == 3 and r["cancelled"] == 1
    assert r["by_week"] == {"2026-12-14": 2, "2026-12-21": 1}


def test_stock_days_of_cover_and_low_filter():
    stocks = [{"supplierArticle": "1030100168", "techSize": "M", "warehouseName": "Коледино", "quantity": 14},
              {"supplierArticle": "870100220", "techSize": "S", "warehouseName": "Казань", "quantity": 50}]
    orders = [order(f"2026-12-{d:02d}") for d in range(1, 25)] * 2          # ~1.7 a day for 1030100168-M
    r = reports.stock_summary(stocks, orders, TODAY)
    first = r["items"][0]
    assert first["item"] == "1030100168-M" and first["days_of_cover"] == 8
    assert r["items"][1]["days_of_cover"] is None                           # no orders, no estimate
    assert [x["item"] for x in reports.stock_summary(stocks, orders, TODAY, low_days=10)["items"]] == ["1030100168-M"]


def test_weekly_report_net_payout():
    rows = [{"sale_dt": "2026-12-15T00:00:00", "doc_type_name": "Продажа", "quantity": 2, "retail_price_withdisc_rub": 38000,
             "ppvz_for_pay": 28000, "delivery_rub": 0, "storage_fee": 0, "penalty": 0},
            {"sale_dt": "2026-12-16T00:00:00", "doc_type_name": "Возврат", "quantity": 1, "retail_price_withdisc_rub": 19000,
             "ppvz_for_pay": 14000, "delivery_rub": 0, "storage_fee": 0, "penalty": 0},
            {"sale_dt": "2026-12-16T00:00:00", "doc_type_name": "", "quantity": 0, "delivery_rub": 600, "storage_fee": 150, "penalty": 0}]
    w = reports.weekly_report(rows, 4, TODAY)["weeks"][0]
    assert w["sold"] == 2 and w["returned"] == 1 and w["to_pay_rub"] == 14000 and w["net_payout_rub"] == 14000 - 750


@respx.mock
def test_wb_client_retries_on_rate_limit_and_explains_bad_token():
    route = respx.get(f"{wb_mod.BASE}{wb_mod.PATHS['sales']}").mock(side_effect=[httpx.Response(429), httpx.Response(200, json=[{"x": 1}])])
    c = wb_mod.WBClient("t", retry_wait=0)
    assert c.sales(TODAY) == [{"x": 1}] and route.call_count == 2
    respx.get(f"{wb_mod.BASE}{wb_mod.PATHS['orders']}").mock(return_value=httpx.Response(401))
    with pytest.raises(wb_mod.WBError, match="401"):
        c.orders(TODAY)


@respx.mock
def test_wb_report_pages_by_rrd_id():
    route = respx.get(f"{wb_mod.BASE}{wb_mod.PATHS['report']}").mock(side_effect=[
        httpx.Response(200, json=[{"rrd_id": 1}, {"rrd_id": 2}]), httpx.Response(200, json=[{"rrd_id": 3}]), httpx.Response(200, json=[])])
    rows = wb_mod.WBClient("t", retry_wait=0).report(TODAY, TODAY, page=2)
    assert [r["rrd_id"] for r in rows] == [1, 2, 3]
    assert route.calls[1].request.url.params["rrdid"] == "2"


def test_refresh_keeps_last_good_data_when_wb_fails(tmp_path):
    c = cache_mod.Cache(tmp_path / "c.sqlite")

    class Fake:
        fail = False
        def sales(self, d): 
            if self.fail: raise wb_mod.WBError("WB down")
            return [sale("2026-12-20")]
        def orders(self, d): return [order("2026-12-20")]
        def stocks(self): return []
        def report(self, a, b): return []

    f = Fake()
    refresh_once(f, c, gap=0, today=TODAY)
    f.fail = True
    refresh_once(f, c, gap=0, today=TODAY)
    assert len(c.get("sales")) == 1                                  # old data kept
    st = {s["dataset"]: s for s in c.status()}
    assert st["sales"]["ok"] is False and "WB down" in st["sales"]["error"] and st["orders"]["ok"] is True


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("CACHE_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("PUBLIC_HOSTS", "ai.example.az")
    import app.server as srv
    srv = importlib.reload(srv)
    srv.today = lambda: TODAY
    srv.cache.put("sales", [sale("2026-12-20"), sale("2026-12-21")])
    srv.cache.put("orders", [order("2026-12-20")])
    return srv


def test_tools_return_cached_summaries(server):
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {"wb_sales", "wb_orders", "wb_stocks", "wb_weekly_report", "data_status"}
    res = asyncio.run(server.mcp.call_tool("wb_sales", {"days": 7}))
    text = json.dumps(res, default=lambda o: getattr(o, "model_dump", lambda: str(o))(), ensure_ascii=False)
    assert re.search(r'\\?"sold\\?": 2', text), text[:500]


def test_mcp_over_http_and_host_check(server):
    from starlette.testclient import TestClient
    hdr = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", "Host": "ai.example.az"}
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"}}}
    with TestClient(server.app, base_url="http://ai.example.az") as client:
        r = client.post("/mcp", json=init, headers=hdr)
        assert r.status_code == 200, r.text
        assert r.json()["result"]["serverInfo"]["name"] == "SN Studio данные"
        r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, headers=hdr)
        assert r.status_code == 200, r.text
        assert len(r.json()["result"]["tools"]) == 5
        bad = client.post("/mcp", json=init, headers={**hdr, "Host": "evil.example"})
        assert bad.status_code in (400, 403, 421)
