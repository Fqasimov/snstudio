"""Command line:
  python -m sn_analytics demo                    create sn_analytics.db with example data
  python -m sn_analytics plan [--kind ПУХОВИК]   purchase plan
  python -m sn_analytics why 1030100168-L        full calculation for one item
  python -m sn_analytics checks                  data and forecast checks
  python -m sn_analytics tune                    choose settings and model (statistical / CatBoost) per product kind
  python -m sn_analytics evaluate                compare models on the past year (replayed forecasts)
  python -m sn_analytics export data.json        data file for the web demo
  python -m sn_analytics ask "вопрос"            ask the assistant (needs YANDEX_API_KEY, YANDEX_FOLDER_ID)
Add --today YYYY-MM-DD to any command to work as of another date (example data ends 2026-11-28)."""

import argparse
import json
from datetime import date

from . import assistant, checks, db, demo_data, evaluate, export_demo, forecast, model

LABEL = {"urgent": "СРОЧНО", "order": "заказать", "excess": "избыток", "low_demand": "мало продаж", "ok": "ок", "no_sales": "нет продаж"}


def main() -> None:
    ap = argparse.ArgumentParser(prog="sn_analytics")
    ap.add_argument("cmd", choices=["demo", "plan", "why", "checks", "tune", "evaluate", "export", "ask", "brief"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--db", default="sn_analytics.db")
    ap.add_argument("--kind")
    ap.add_argument("--today", type=date.fromisoformat)
    a = ap.parse_args()
    con = db.connect(a.db)
    today = a.today or (date(2026, 11, 28) if a.cmd == "demo" else date.today())

    if a.cmd == "demo":
        demo_data.fill(con, today)
        print(f"Example data written to {a.db} (2 years up to {today}).")
    elif a.cmd == "plan":
        for p in forecast.plan(con, today):
            if (a.kind and p.kind != a.kind.upper()) or p.status not in ("urgent", "order", "excess", "low_demand"):
                continue
            print(f"{LABEL[p.status]:<11} {p.sku:<15} {p.name[:30]:<30} склад {p.stock:>4}  в пути {p.incoming:>3}  "
                  f"~{p.weekly_now:>5.1f}/нед  заказать {p.order_qty:>4}  до {p.order_by or '—'}  закончится {p.stockout or '—'}")
    elif a.cmd == "why":
        print(json.dumps(forecast.plan(con, today, sku=a.arg)[0].as_dict(), ensure_ascii=False, indent=2))
    elif a.cmd == "checks":
        for i in checks.run(con, today):
            print(f"[{i['level']}] {i['title']}\n  {i['detail']}" + "".join(f"\n  - {x}" for x in i["items"][:8]))
    elif a.cmd == "tune":
        for r in forecast.tune(con, today):
            if r["kind"] == "ВСЕ":
                print(f"\nИтого на проверочных последних 4 месяцах: ошибка {r['holdout_error_pct']}% "
                      f"(с настройками по умолчанию {r['holdout_default_error_pct']}%). Настройки выбирались на более ранних "
                      f"датах; проверочные месяцы только отсеивали изменения, которые на них ухудшали прогноз.")
            else:
                model_name = "статистика + CatBoost" if r["model"] == "ml" else "статистика"
                print(f"{r['kind']:<14} {model_name:<22} уровень по {r['level_weeks']} нед., сезон ±{r['smooth_weeks']} нед. "
                      f"Ошибка {r['holdout_error_pct']}% (было {r['holdout_default_error_pct']}%)")
    elif a.cmd == "evaluate":
        # the saved CatBoost model was trained on data after these dates, so it is scored only inside tune()
        res = evaluate.evaluate(con, today, {"naive": model.forecast_naive, "seasonal_naive": model.forecast_seasonal_naive,
                                             "v1": model.forecast_v1, "stat": model.forecast_stat})
        print(evaluate.table(res))
        for r in con.execute("SELECT * FROM forecast_params ORDER BY kind"):
            print(f"  выбрано для {r['kind']}: {'статистика + CatBoost' if r['model'] == 'ml' else 'статистика'}, "
                  f"ошибка на проверочных месяцах {r['error_pct']}% (по умолчанию {r['default_error_pct']}%)")
    elif a.cmd == "export":
        export_demo.export(con, today, a.arg or "data.json")
        print(f"Wrote {a.arg or 'data.json'}")
    elif a.cmd == "ask":
        print(assistant.ask(con, a.arg, today, confirm=lambda n, args: input(f"Подтвердить {n} {args}? (да/нет) ").strip().lower() == "да")[0])
    elif a.cmd == "brief":
        print(assistant.morning_brief(con, today))


if __name__ == "__main__":
    main()
