"""SQLite storage. One table per thing the marketplaces give us, plus what only the brand knows
(cost price, production lead time, minimum batch, goods already ordered from the factory)."""

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    sku TEXT PRIMARY KEY,          -- артикул-размер, e.g. 1030100168-M
    article TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,            -- ПУХОВИК, ПЛАТЬЕ, ...
    color TEXT,
    size TEXT,
    price REAL NOT NULL,           -- base retail price
    cost REAL                      -- себестоимость; NULL = not entered yet
);
CREATE TABLE IF NOT EXISTS sales_daily (
    date TEXT NOT NULL,            -- YYYY-MM-DD
    marketplace TEXT NOT NULL,     -- wb | ozon | lamoda
    sku TEXT NOT NULL,
    ordered INTEGER NOT NULL,      -- заказано
    bought INTEGER NOT NULL,       -- выкуплено
    returned INTEGER NOT NULL,     -- отказ / возврат
    revenue REAL NOT NULL,         -- за выкупленные
    commission REAL NOT NULL,
    logistics REAL NOT NULL,
    PRIMARY KEY (date, marketplace, sku)
);
CREATE TABLE IF NOT EXISTS stock (
    marketplace TEXT NOT NULL,
    sku TEXT NOT NULL,
    qty INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (marketplace, sku)
);
CREATE TABLE IF NOT EXISTS incoming (   -- ordered from the factory, not yet on marketplace warehouses
    sku TEXT NOT NULL,
    qty INTEGER NOT NULL,
    eta TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS supply_terms (  -- per product kind
    kind TEXT PRIMARY KEY,
    lead_time_days INTEGER NOT NULL,       -- от заказа на производстве до появления на складе МП
    min_batch INTEGER NOT NULL DEFAULT 1   -- минимальная партия на артикул-размер
);
CREATE TABLE IF NOT EXISTS sync_log (
    marketplace TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    ok INTEGER NOT NULL,
    message TEXT
);
CREATE TABLE IF NOT EXISTS forecast_params (  -- chosen by forecast.tune() on the brand's own history
    kind TEXT PRIMARY KEY,
    level_weeks INTEGER NOT NULL,
    smooth_weeks INTEGER NOT NULL,
    error_pct REAL NOT NULL,
    default_error_pct REAL NOT NULL,
    tuned_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sales_sku ON sales_daily (sku, date);
"""


def connect(path: str | Path = "sn_analytics.db") -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con
