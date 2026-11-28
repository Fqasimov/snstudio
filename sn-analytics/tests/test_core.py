import json
from datetime import date, timedelta
from types import SimpleNamespace as NS

import pytest

import os

from sn_analytics import assistant, checks, db, demo_data, evaluate, forecast, model, tools

TODAY = date(2026, 11, 28)


@pytest.fixture(scope="module")
def con():
    c = db.connect(":memory:")
    demo_data.fill(c, TODAY)
    return c


def test_seasonal_index_peaks_in_winter_for_puffers(con):
    p = forecast.plan(con, TODAY, sku="1030100168-L")[0]
    assert 44 <= p.why["season_peak_week"] <= 53 or p.why["season_peak_week"] <= 4  # 11.11 and black friday pull it to late Nov
    assert p.why["kind_growth_per_month_pct"] > 0                             # the brand grows in the example data


def test_flat_history_gives_flat_index():
    weeks = [date(2025, 1, 6) + timedelta(weeks=i) for i in range(104)]
    idx, growth = model.seasonal_index([10.0] * 104, weeks, 2)
    assert all(abs(v - 1) < 1e-9 for v in idx.values()) and abs(growth) < 1e-9


def test_missing_history_is_not_zero_demand():
    weeks = [date(2025, 1, 6) + timedelta(weeks=i) for i in range(104)]
    idx, growth = model.seasonal_index([0.0] * 30 + [10.0] * 74, weeks, 2)
    assert all(abs(v - 1) < 1e-9 for v in idx.values()) and abs(growth) < 1e-9


def test_growth_is_found_with_less_than_two_years():
    weeks = [date(2025, 1, 6) + timedelta(weeks=i) for i in range(104)]
    series = [None] * 30 + [10.0 * 1.004 ** i for i in range(74)]     # ~23% a year, 74 weeks of data
    _, growth = model.seasonal_index(series, weeks, 2)
    assert 0.003 < growth < 0.005


def test_sold_out_weeks_do_not_look_like_no_demand(con):
    h = model.load_history(con, TODAY)
    s = max(h.sales, key=lambda x: sum(h.sales[x][-12:]))               # a best-seller
    before = model.forecast_stat(h)[s].info["level"]
    h.sales[s][-4:] = [0.0] * 4                                         # sold out for the last 4 weeks
    h.instock[s][-4:] = [0.0] * 4
    assert model.forecast_stat(h)[s].info["level"] > 0.7 * before          # stock-aware model keeps the demand
    assert model.forecast_v1(h)[s].info["level"] < 0.7 * before            # the first version thought demand vanished


def test_discounts_are_recognised(con):
    h = model.load_history(con, TODAY)
    fc = model.forecast_stat(h)
    dress = next(s for s in fc if h.products[s]["kind"] == "ПЛАТЬЕ")
    assert fc[dress].info["elasticity"] > 0.3                           # example data: dresses react strongly to discounts


def test_order_quantity_rules(con):
    for p in forecast.plan(con, TODAY):
        assert p.order_qty == 0 or p.order_qty >= p.min_batch           # minimum batch respected
        assert (p.order_qty > 0) == (p.status in ("urgent", "order"))     # only order when status says so
        assert abs(p.why["stock_at_arrival"] - (p.stock + p.incoming - p.why["demand_before_arrival"])) <= 1  # incoming counted
        if p.status == "urgent":
            assert p.stockout and p.stockout < TODAY + timedelta(days=p.lead_time_days)


def test_improved_model_beats_first_version_and_naive(con):
    r = evaluate.evaluate(con, TODAY, {"naive": model.forecast_naive, "v1": model.forecast_v1, "stat": model.forecast_stat}, count=6)
    assert r["stat"]["total"]["wape"] < r["v1"]["total"]["wape"] < r["naive"]["total"]["wape"]
    assert abs(r["stat"]["bias"]) < abs(r["v1"]["bias"])


def test_backtest_accuracy_is_reasonable(con):
    assert forecast.backtest(con, TODAY)["wape_pct"] < 35


def test_checks_find_planted_problems(con):
    titles = " ".join(i["title"] for i in checks.run(con, TODAY))
    assert "Lamoda" in titles and "себестоимости" in titles


def test_tools_reject_unknown_args_and_names(con):
    assert "error" in tools.call(con, TODAY, "drop_tables", {})
    r = tools.call(con, TODAY, "sales_summary", {"days": 7, "evil": 1})
    assert r["current"]["orders"] > 0


class FakeModel:
    """Plays a scripted conversation: first asks for a tool, then answers."""

    def __init__(self, script):
        self.script, self.seen = list(script), []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kw):
        self.seen.append(kw["messages"])
        step = self.script.pop(0)
        calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(step.get("calls", []))]
        return NS(choices=[NS(message=NS(content=step.get("text"), tool_calls=calls or None))])


def test_assistant_runs_tool_and_answers(con):
    fake = FakeModel([{"calls": [("purchase_plan", {"kind": "ПУХОВИК"})]}, {"text": "Срочно заказать пуховики."}])
    answer, history = assistant.ask(con, "Сколько заказать пуховиков?", TODAY, client=fake, model="m")
    assert answer == "Срочно заказать пуховики."
    tool_msg = next(m for m in history if m["role"] == "tool")
    assert json.loads(tool_msg["content"])["items"][0]["kind"] == "ПУХОВИК"


def test_assistant_cannot_change_data_without_confirmation(con):
    before = con.execute("SELECT lead_time_days FROM supply_terms WHERE kind='ПУХОВИК'").fetchone()[0]
    fake = FakeModel([{"calls": [("set_supply_terms", {"kind": "ПУХОВИК", "lead_time_days": 5})]}, {"text": "ок"}])
    assistant.ask(con, "поменяй срок", TODAY, client=fake, model="m")
    assert con.execute("SELECT lead_time_days FROM supply_terms WHERE kind='ПУХОВИК'").fetchone()[0] == before


def test_tuning_never_makes_latest_months_worse(monkeypatch):
    c = db.connect(":memory:")
    demo_data.fill(c, TODAY)
    monkeypatch.setattr(forecast, "GRID", {"level_weeks": [6, 12], "smooth_weeks": [2, 4]})   # small grid keeps the test fast
    res = forecast.tune(c, TODAY, with_ml=False)
    total = res[-1]
    assert total["kind"] == "ВСЕ" and total["holdout_error_pct"] <= total["holdout_default_error_pct"]
    assert forecast.load_params(c)                       # settings saved and used by plan()


@pytest.mark.skipif(not os.environ.get("RUN_SLOW"), reason="trains CatBoost 13 times (~1.5 min); RUN_SLOW=1 to run")
def test_ml_only_used_where_it_wins():
    c = db.connect(":memory:")
    demo_data.fill(c, TODAY)
    res = forecast.tune(c, TODAY)
    ml = res[-1]["ml"]["kinds"]
    for kind, r in ml.items():
        if r["uses_ml"]:
            assert r["ml_train"] < r["stat_train"] and r["ml_hold"] <= r["stat_hold"]
    if any(r["uses_ml"] for r in ml.values()):
        p = forecast.plan(c, TODAY)
        assert any(x.why["ml_correction"] for x in p)    # the saved model is applied
