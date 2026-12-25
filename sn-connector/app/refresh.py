"""Pull data from Wildberries into the cache. Run once, or with --loop every hour.

    python -m app.refresh            # one pass
    python -m app.refresh --loop     # forever, every REFRESH_MINUTES (default 60)
"""

from __future__ import annotations

import argparse
import logging
import os
import time
from datetime import date, timedelta

from .cache import Cache
from .wb import WBClient, WBError

log = logging.getLogger("refresh")
HISTORY_DAYS = int(os.environ.get("HISTORY_DAYS", "90"))
REPORT_WEEKS = int(os.environ.get("REPORT_WEEKS", "8"))
GAP_SECONDS = float(os.environ.get("WB_GAP_SECONDS", "65"))   # WB statistics: ~1 request per minute per method


def refresh_once(wb: WBClient, cache: Cache, gap: float = GAP_SECONDS, today: date | None = None) -> None:
    today = today or date.today()
    jobs = [
        ("sales", lambda: wb.sales(today - timedelta(days=HISTORY_DAYS))),
        ("orders", lambda: wb.orders(today - timedelta(days=HISTORY_DAYS))),
        ("stocks", wb.stocks),
        ("report", lambda: wb.report(today - timedelta(weeks=REPORT_WEEKS), today)),
    ]
    for i, (name, fetch) in enumerate(jobs):
        try:
            rows = fetch()
            cache.put(name, rows)
            log.info("%s: %d rows", name, len(rows))
        except (WBError, Exception) as e:  # keep the last good data, record the error
            cache.fail(name, str(e))
            log.warning("%s failed: %s", name, e)
        if i < len(jobs) - 1:
            time.sleep(gap)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", action="store_true")
    a = ap.parse_args()
    wb = WBClient(os.environ.get("WB_TOKEN", ""))
    cache = Cache(os.environ.get("CACHE_PATH", "/data/cache.sqlite"))
    minutes = float(os.environ.get("REFRESH_MINUTES", "60"))
    while True:
        refresh_once(wb, cache)
        if not a.loop:
            return
        time.sleep(minutes * 60)


if __name__ == "__main__":
    main()
