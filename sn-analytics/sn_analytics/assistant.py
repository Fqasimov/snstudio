"""The business assistant: YandexGPT with access to the analytics functions in tools.py.

Uses Yandex AI Studio's OpenAI-compatible API, so the standard `openai` client works:
  base_url = https://llm.api.cloud.yandex.net/v1, api_key = Yandex API key, project = folder ID,
  model = gpt://<folder ID>/yandexgpt/latest
Environment: YANDEX_API_KEY, YANDEX_FOLDER_ID, optional YANDEX_MODEL (default yandexgpt/latest).
"""

from __future__ import annotations

import json
import os
from datetime import date
from typing import Callable

from . import tools

SYSTEM = """Ты — аналитик и помощник руководителя бренда одежды SN Studio. Бренд продаёт на Wildberries (основная площадка), Ozon и Lamoda.
Руководитель читает ответы с телефона.

Правила:
- Все цифры бери только из функций. Никогда не придумывай и не пересчитывай числа сам. Если данных нет — так и скажи.
- Перед ответом о закупке вызывай purchase_plan. Перед ответом о продажах — sales_summary, orders_trend или top_products.
- Ты советуешь, решение принимает руководитель. Ничего не заказывай и не меняй без его прямой просьбы.
- Если data_checks показывает проблему с данными, которая влияет на ответ, предупреди об этом.
- Пиши коротко: сначала вывод и рекомендация, затем 3–6 ключевых цифр. Деньги — в рублях с пробелами между разрядами.
- Артикулы пиши полностью (например, 1030100168-M), чтобы их можно было найти.
- Отвечай по-русски."""

MAX_STEPS = 8


def make_client():
    from openai import OpenAI  # imported here so the rest of the package works without it
    folder = os.environ["YANDEX_FOLDER_ID"]
    client = OpenAI(api_key=os.environ["YANDEX_API_KEY"], base_url="https://llm.api.cloud.yandex.net/v1", project=folder)
    model = f"gpt://{folder}/{os.environ.get('YANDEX_MODEL', 'yandexgpt/latest')}"
    return client, model


def ask(con, question: str, today: date | None = None, history: list[dict] | None = None,
        client=None, model: str | None = None, confirm: Callable[[str, dict], bool] | None = None) -> tuple[str, list[dict]]:
    """Answer one question. Returns the answer and the updated message history (for follow-ups).

    `confirm(name, args)` is asked before any tool that changes data; without it such calls are refused."""
    today = today or date.today()
    if client is None:
        client, model = make_client()
    messages = list(history or [{"role": "system", "content": SYSTEM}])
    messages.append({"role": "user", "content": f"Сегодня {today.isoformat()}. {question}"})
    schema = tools.openai_style_tools()

    for _ in range(MAX_STEPS):
        resp = client.chat.completions.create(model=model, messages=messages, tools=schema, temperature=0.2)
        msg = resp.choices[0].message
        calls = msg.tool_calls or []
        messages.append({"role": "assistant", "content": msg.content or "",
                         **({"tool_calls": [{"id": c.id, "type": "function",
                                             "function": {"name": c.function.name, "arguments": c.function.arguments}} for c in calls]} if calls else {})})
        if not calls:
            return msg.content or "", messages
        for c in calls:
            try:
                args = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                result = {"error": "Аргументы не в формате JSON"}
            else:
                if c.function.name in tools.WRITE_TOOLS and not (confirm and confirm(c.function.name, args)):
                    result = {"error": "Руководитель не подтвердил изменение. Ничего не изменено."}
                else:
                    result = tools.call(con, today, c.function.name, args)
            messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(result, ensure_ascii=False, default=str)})
    return "Не удалось получить ответ за отведённое число шагов. Попробуйте задать вопрос конкретнее.", messages


def morning_brief(con, today: date | None = None, **kw) -> str:
    """Daily summary the app sends as a push notification / first screen."""
    text, _ = ask(con, "Составь утреннюю сводку: как идут заказы (неделя к неделе), что срочно заказать на производстве, "
                       "какие проблемы с данными или возвратами. Не больше 8 строк.", today, **kw)
    return text
