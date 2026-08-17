"""Вспомогательные функции разбора цен, общие для провайдеров."""
from __future__ import annotations

import re
from typing import Any, Iterator, List, Optional

# Названия ключей в JSON, под которыми обычно лежит цена.
DEFAULT_PRICE_KEYS = (
    "price", "amount", "total", "totalprice", "fare", "value", "cost", "minprice",
)

_NUM_RE = re.compile(r"[-+]?\d[\d\s.,]*")


def parse_money(text: str) -> Optional[float]:
    """Извлекает число из строки цены вида '12 490 ₽', '12.490,00', '12,490.50'.

    Возвращает float или None, если чисел нет.
    """
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = _NUM_RE.search(str(text))
    if not m:
        return None
    raw = m.group(0).strip().replace(" ", "").replace(" ", "")
    if not raw:
        return None
    # Определяем десятичный разделитель по последнему знаку , или .
    last_dot = raw.rfind(".")
    last_comma = raw.rfind(",")
    if last_dot == -1 and last_comma == -1:
        digits = raw
    elif last_comma > last_dot:
        # запятая — десятичный разделитель
        digits = raw.replace(".", "").replace(",", ".")
    else:
        # точка — десятичный разделитель
        digits = raw.replace(",", "")
    try:
        return float(digits)
    except ValueError:
        return None


def iter_numbers_by_keys(
    obj: Any, price_keys: tuple = DEFAULT_PRICE_KEYS
) -> Iterator[float]:
    """Рекурсивно обходит JSON-структуру и отдаёт числовые значения,
    лежащие под ключами из ``price_keys`` (регистронезависимо).

    Устойчиво к изменениям схемы ответа: не привязано к конкретному пути.
    """
    keyset = {k.lower() for k in price_keys}
    stack: List[Any] = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                if isinstance(v, (dict, list)):
                    stack.append(v)
                elif isinstance(k, str) and k.lower().replace("_", "") in keyset:
                    num = parse_money(v) if isinstance(v, str) else (
                        float(v) if isinstance(v, (int, float)) else None
                    )
                    if num is not None and num > 0:
                        yield num
        elif isinstance(cur, list):
            stack.extend(cur)


def min_price_from_json(obj: Any, price_keys: tuple = DEFAULT_PRICE_KEYS):
    """Возвращает (минимальная цена | None, количество найденных значений)."""
    values = list(iter_numbers_by_keys(obj, price_keys))
    if not values:
        return None, 0
    return min(values), len(values)
