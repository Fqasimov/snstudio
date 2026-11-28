import json
from datetime import date, timedelta
from types import SimpleNamespace as NS

import pytest

from sn_analytics import assistant, checks, db, demo_data, forecast, tools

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
    idx, growth = forecast.seasonal_index([10.0] * 104, weeks)
    assert all(abs(v - 1) < 1e-9 for v in idx.values()) and abs(growth) < 1e-9


def test_missing_history_is_not_zero_demand():
    weeks = [date(2025, 1, 6) + timedelta(weeks=i) for i in range(104)]
    idx, _ = forecast.seasonal_index([0.0] * 30 + [10.0] * 74, weeks)
    assert all(abs(v - 1) < 1e-9 for v in idx.values())


def test_order_quantity_rules(con):
    plans = forecast.plan(con, TODAY)
    for p in plans:
        assert p.order_qty == 0 or p.order_qty >= p.min_batch           # minimum batch respected
        assert (p.order_qty > 0) == (p.status in ("urgent", "order"))     # only order when status says so
        if p.status == "urgent":
            assert p.stockout and p.stockout < TODAY + timedelta(days=p.lead_time_days)


def test_incoming_batch_counts_against_order(con):
    p = forecast.plan(con, TODAY, sku="1030100168-M")[0]
    assert p.incoming == 60 and p.order_qty == 0


def test_backtest_accuracy_is_reasonable(con):
    assert forecast.backtest(con, TODAY)["wape_pct"] < 25


def test_checks_find_planted_problems(con):
    titles = " ".join(i["title"] for i in checks.run(con, TODAY))
    assert "lamoda" in titles and "себестоимости" in titles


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
    fake = FakeModel([{"calls": [("purchase_plan", {"kind": "ПУХОВИК", "status": "urgent"})]}, {"text": "Срочно заказать пуховики."}])
    answer, history = assistant.ask(con, "Сколько заказать пуховиков?", TODAY, client=fake, model="m")
    assert answer == "Срочно заказать пуховики."
    tool_msg = next(m for m in history if m["role"] == "tool")
    assert json.loads(tool_msg["content"])["items"][0]["kind"] == "ПУХОВИК"


def test_assistant_cannot_change_data_without_confirmation(con):
    before = con.execute("SELECT lead_time_days FROM supply_terms WHERE kind='ПУХОВИК'").fetchone()[0]
    fake = FakeModel([{"calls": [("set_supply_terms", {"kind": "ПУХОВИК", "lead_time_days": 5})]}, {"text": "ок"}])
    assistant.ask(con, "поменяй срок", TODAY, client=fake, model="m")
    assert con.execute("SELECT lead_time_days FROM supply_terms WHERE kind='ПУХОВИК'").fetchone()[0] == before


def test_tuning_never_makes_latest_month_worse():
    c = db.connect(":memory:")
    demo_data.fill(c, TODAY)
    res = forecast.tune(c, TODAY, cutoffs=3)
    total = res[-1]
    assert total["kind"] == "ВСЕ" and total["holdout_error_pct"] <= total["holdout_default_error_pct"]
    assert forecast.load_params(c)                       # settings saved and used by plan()
