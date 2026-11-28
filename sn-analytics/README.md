# SN Studio — marketplace analytics

Sales analytics, purchase planning and a YandexGPT assistant for SN Studio (Wildberries, Ozon, Lamoda).
Python 3.11+. Until the marketplace API keys are connected, it runs on realistic example data built on
the brand's real product list.

```bash
pip install catboost numpy openai pytest
python -m sn_analytics demo                      # example data -> sn_analytics.db (ends 2026-11-28)
python -m sn_analytics tune     --today 2026-11-28  # choose settings + model per product kind (~1.5 min)
python -m sn_analytics evaluate --today 2026-11-28  # compare models on the past year
python -m sn_analytics plan     --today 2026-11-28  # what to order, how many, by when
python -m sn_analytics why 1030100168-L --today 2026-11-28
python -m sn_analytics checks   --today 2026-11-28  # data problems and our own forecast accuracy
python -m sn_analytics export data.json --today 2026-11-28   # data for the web demo (analytics-demo/)
YANDEX_API_KEY=... YANDEX_FOLDER_ID=... python -m sn_analytics ask "Сколько заказать пуховиков?"
python -m pytest tests            # RUN_SLOW=1 also trains CatBoost
```

## Modules

| File | What it does |
|---|---|
| `db.py` | SQLite schema: products, daily sales, stock and price snapshots, supply terms, tuned settings, saved ML model |
| `model.py` | Demand forecasts: the statistical model, the first version and two simple baselines |
| `ml.py` | CatBoost correction of the statistical forecast, trained on its past errors |
| `evaluate.py` | Rolling evaluation: replays forecasts at 13 past dates and scores them |
| `forecast.py` | Purchase plan (order quantity, order-by date, stock-out date, status), tuning, monthly profit |
| `checks.py` | Self-checks: failed syncs, missing cost prices, sold-out best-sellers, return spikes, forecast accuracy |
| `tools.py`, `assistant.py` | YandexGPT assistant with access to the functions above (via Yandex AI Studio's OpenAI-compatible API) |
| `demo_data.py`, `export_demo.py` | Example data and the web-demo export |

## How the forecast works

Per артикул-размер, net sales (выкупы) per week, assuming the item is in stock at its regular price:

1. **Sold-out days are missing data, not zero demand.** A day counts as in stock only if there was stock
   at its start. Weeks with fewer than 3 in-stock days are ignored; others are scaled to a full week.
2. **Season shape per product kind**, measured against the brand's growth (year-over-year on every pair of
   weeks that have data, so it works with less than two years).
3. **Discounts:** how strongly a kind reacts to discounts is estimated from its history and removed from
   the level, so a past promotion does not inflate the forecast.
4. **Slow sizes lean on their article:** a size's level is blended with (article level × the size's share);
   the less the size sold, the more weight the article gets.
5. **CatBoost correction** (only for kinds where it proved better): learns from past forecast errors —
   early/late season, momentum, marketplace promotions, recent stock-outs, discounts, new products.

`tune` picks per kind the settings (level window, season smoothing) and the model. It replays forecasts
at 13 dates over the last year (every 4 weeks, 8 weeks ahead): the 9 older dates choose, the 4 recent
ones can only veto a change that makes them worse. CatBoost is retrained before each replay date on
outcomes known by then, so it is never scored on data it learned from.

## Accuracy on the example data

Error of each item's 8-week total (in-stock weeks), replayed at 13 dates over the past year:

| Model | Error | Bias |
|---|---|---|
| tuned, with CatBoost where it wins (on the 4 check months) | 21.1% | |
| statistical model, default settings | 24.4% | −7.5% |
| first version | 27.1% | −15.5% |
| average of the last 4 weeks | 29.4% | −11.5% |

These numbers describe the example data only. Real accuracy is known after running `tune` and
`evaluate` on the brand's own history; both are built to be run monthly on real data.
