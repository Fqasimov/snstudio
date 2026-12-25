"""Minimal Wildberries API client (statistics API, read-only token).

Endpoints and field names follow WB's public documentation (dev.wildberries.ru).
WB changes method versions from time to time: if a call starts returning 404,
check the current path there and update it in PATHS.
"""

from __future__ import annotations

import time
from datetime import date

import httpx

BASE = "https://statistics-api.wildberries.ru"
PATHS = {
    "sales": "/api/v1/supplier/sales",
    "orders": "/api/v1/supplier/orders",
    "stocks": "/api/v1/supplier/stocks",
    "report": "/api/v5/supplier/reportDetailByPeriod",
}


class WBError(RuntimeError):
    pass


class WBClient:
    def __init__(self, token: str, base: str = BASE, timeout: float = 120.0, retry_wait: float = 65.0):
        if not token:
            raise WBError("WB_TOKEN is empty: create a read-only token in the seller portal (Profile → Settings → API access)")
        self.http = httpx.Client(base_url=base, headers={"Authorization": token}, timeout=timeout)
        self.retry_wait = retry_wait

    def _get(self, path: str, params: dict) -> list[dict]:
        for attempt in range(3):
            r = self.http.get(path, params=params)
            if r.status_code == 429:           # WB rate limit: wait and retry
                time.sleep(self.retry_wait)
                continue
            if r.status_code == 401:
                raise WBError("WB rejected the token (401): check that it is valid and has the Statistics category")
            if r.status_code >= 400:
                raise WBError(f"WB {path} answered {r.status_code}: {r.text[:300]}")
            data = r.json()
            return data if isinstance(data, list) else []
        raise WBError(f"WB {path}: still rate-limited after 3 attempts")

    def sales(self, date_from: date) -> list[dict]:
        return self._get(PATHS["sales"], {"dateFrom": date_from.isoformat()})

    def orders(self, date_from: date) -> list[dict]:
        return self._get(PATHS["orders"], {"dateFrom": date_from.isoformat()})

    def stocks(self) -> list[dict]:
        return self._get(PATHS["stocks"], {"dateFrom": "2019-06-20"})

    def report(self, date_from: date, date_to: date, page: int = 100_000) -> list[dict]:
        """Weekly sales report (отчёт о реализации), paged by rrd_id."""
        rows, rrdid = [], 0
        while True:
            part = self._get(PATHS["report"], {"dateFrom": date_from.isoformat(), "dateTo": date_to.isoformat(),
                                               "rrdid": rrdid, "limit": page})
            if not part:
                return rows
            rows += part
            rrdid = part[-1].get("rrd_id", 0)
            if len(part) < page:
                return rows
            time.sleep(self.retry_wait)        # one request per minute for this method
