"""SQLite cache: the refresher writes WB rows here every hour; the MCP tools only read.
This keeps ChatGPT fast and away from WB's strict rate limits."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS dataset (
    name TEXT PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    ok INTEGER NOT NULL,
    message TEXT,
    rows TEXT NOT NULL
);
"""


class Cache:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)

    def put(self, name: str, rows: list[dict]) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.con.execute("INSERT OR REPLACE INTO dataset VALUES (?,?,?,?,?)", (name, now, 1, None, json.dumps(rows, ensure_ascii=False)))
        self.con.commit()

    def fail(self, name: str, message: str) -> None:
        """Record a failed refresh without losing the last good data."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cur = self.con.execute("SELECT rows FROM dataset WHERE name = ?", (name,)).fetchone()
        rows = cur["rows"] if cur else "[]"
        self.con.execute("INSERT OR REPLACE INTO dataset VALUES (?,?,?,?,?)", (name, now, 0, message[:500], rows))
        self.con.commit()

    def get(self, name: str) -> list[dict]:
        r = self.con.execute("SELECT rows FROM dataset WHERE name = ?", (name,)).fetchone()
        return json.loads(r["rows"]) if r else []

    def status(self) -> list[dict]:
        return [{"dataset": r["name"], "updated_utc": r["fetched_at"], "ok": bool(r["ok"]), "error": r["message"]}
                for r in self.con.execute("SELECT name, fetched_at, ok, message FROM dataset ORDER BY name")]
