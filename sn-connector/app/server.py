"""MCP server for ChatGPT: read-only tools over the WB cache.

Run:  uvicorn app.server:app --host 0.0.0.0 --port 8000
Endpoint: /mcp (put it behind HTTPS; see Caddyfile).
"""

from __future__ import annotations

import os
from datetime import date

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from . import reports
from .cache import Cache

cache = Cache(os.environ.get("CACHE_PATH", "/data/cache.sqlite"))
today = date.today  # replaced in tests

mcp = MCPServer(
    name="SN Studio данные",
    instructions=("Данные Wildberries бренда SN Studio: продажи, заказы, остатки, еженедельный отчёт о реализации. "
                  "Данные обновляются раз в час; время обновления — в data_status. Все суммы в рублях. "
                  "Используй эти цифры как есть и называй период, за который они."),
)


@mcp.tool(title="Продажи Wildberries")
def wb_sales(days: int = 7, article: str = "") -> dict:
    """Продажи и возвраты Wildberries за последние N дней (по умолчанию 7), сравнение с предыдущим
    таким же периодом и лучшие позиции. article — начало артикула, чтобы смотреть одну модель."""
    return reports.sales_summary(cache.get("sales"), max(1, min(days, 90)), today(), article or None)


@mcp.tool(title="Заказы Wildberries")
def wb_orders(days: int = 28, article: str = "") -> dict:
    """Заказы Wildberries за последние N дней (по умолчанию 28): итог, по неделям, лучшие позиции.
    Отвечает на вопрос, растут ли заказы."""
    return reports.orders_summary(cache.get("orders"), max(1, min(days, 90)), today(), article or None)


@mcp.tool(title="Остатки Wildberries")
def wb_stocks(article: str = "", low_days: int = -1) -> dict:
    """Остатки на складах Wildberries по позициям, с днями запаса по заказам за 28 дней.
    low_days — показать только позиции, которых хватит не больше чем на столько дней."""
    return reports.stock_summary(cache.get("stocks"), cache.get("orders"), today(), article or None,
                                 None if low_days < 0 else low_days)


@mcp.tool(title="Отчёт о реализации WB")
def wb_weekly_report(weeks: int = 4) -> dict:
    """Еженедельный отчёт о реализации Wildberries: продажи, возвраты, к перечислению, логистика,
    хранение, штрафы и итог к выплате по неделям."""
    return reports.weekly_report(cache.get("report"), max(1, min(weeks, 8)), today())


@mcp.tool(title="Состояние данных")
def data_status() -> list[dict]:
    """Когда данные последний раз обновлялись из Wildberries и были ли ошибки."""
    return cache.status()


_hosts = [h.strip() for h in os.environ.get("PUBLIC_HOSTS", "").split(",") if h.strip()]
app = mcp.streamable_http_app(
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=bool(_hosts),
        allowed_hosts=_hosts + ["localhost:8000", "127.0.0.1:8000"],
        allowed_origins=["https://chatgpt.com", "https://chat.openai.com"],
    ),
)
