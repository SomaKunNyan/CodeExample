"""HTTP-провайдер: получает цены через внутренний XHR-эндпоинт aeroflot.ru.

ВАЖНО: у Aeroflot нет официального публичного API цен, а сайт защищён
анти-ботом (Qrator). Точный URL и параметры запроса нужно один раз снять из
DevTools браузера (вкладка Network) при реальном поиске и вписать в конфиг
(секция ``http`` в config.json). Провайдер:

  1. подставляет параметры запроса (origin/destination/date) в шаблон URL и
     тела запроса из конфига;
  2. выполняет запрос с заданными заголовками;
  3. рекурсивно ищет в JSON-ответе минимальное значение под "ценовыми"
     ключами — это устойчиво к небольшим изменениям схемы ответа.

Если сайт ответит HTML с проверкой Qrator вместо JSON — провайдер вернёт
PriceResult с ошибкой, и стоит переключиться на browser-провайдер.
"""
from __future__ import annotations

import json
from string import Template
from typing import Any, Dict, Optional

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None  # type: ignore

from ..models import PriceResult, SearchQuery
from .base import FlightPriceProvider
from .util import DEFAULT_PRICE_KEYS, min_price_from_json

# Заголовки, имитирующие обращение самого сайта. Для реальной работы
# скопируйте актуальные значения (в т.ч. cookie/токен) из DevTools.
DEFAULT_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Referer": "https://www.aeroflot.ru/",
    "Origin": "https://www.aeroflot.ru",
    "X-Requested-With": "XMLHttpRequest",
}


def _subst(value: Any, mapping: Dict[str, str]) -> Any:
    """Рекурсивно подставляет ${placeholder} в строках структуры."""
    if isinstance(value, str):
        return Template(value).safe_substitute(mapping)
    if isinstance(value, dict):
        return {k: _subst(v, mapping) for k, v in value.items()}
    if isinstance(value, list):
        return [_subst(v, mapping) for v in value]
    return value


class AeroflotHttpProvider(FlightPriceProvider):
    name = "aeroflot-http"

    def __init__(self, http_config: Dict[str, Any]):
        if requests is None:
            raise RuntimeError("Требуется пакет 'requests' (pip install requests)")
        cfg = http_config or {}
        self.url_template: str = cfg.get("url", "")
        self.method: str = cfg.get("method", "GET").upper()
        self.headers: Dict[str, str] = {**DEFAULT_HEADERS, **cfg.get("headers", {})}
        self.params_template: Dict[str, Any] = cfg.get("params", {})
        self.body_template: Any = cfg.get("body")
        self.price_keys = tuple(cfg.get("price_keys", DEFAULT_PRICE_KEYS))
        self.timeout: float = cfg.get("timeout", 20.0)
        self.date_format: str = cfg.get("date_format", "%Y-%m-%d")
        self.session = requests.Session()

    def _mapping(self, q: SearchQuery) -> Dict[str, str]:
        return {
            "origin": q.origin,
            "destination": q.destination,
            "depart_date": q.depart_date.strftime(self.date_format),
            "return_date": q.return_date.strftime(self.date_format) if q.return_date else "",
            "adults": str(q.adults),
            "currency": q.currency,
        }

    def get_min_price(self, query: SearchQuery) -> PriceResult:
        if not self.url_template:
            return PriceResult(
                query=query, min_price=None, currency=query.currency,
                provider=self.name,
                error="Не задан http.url в конфиге (снимите запрос из DevTools).",
            )

        mapping = self._mapping(query)
        url = Template(self.url_template).safe_substitute(mapping)
        params = _subst(self.params_template, mapping)
        body = _subst(self.body_template, mapping) if self.body_template is not None else None

        try:
            if self.method == "GET":
                resp = self.session.get(
                    url, params=params, headers=self.headers, timeout=self.timeout
                )
            else:
                json_body = body if isinstance(body, (dict, list)) else None
                data_body = body if isinstance(body, str) else None
                resp = self.session.request(
                    self.method, url, params=params, json=json_body,
                    data=data_body, headers=self.headers, timeout=self.timeout,
                )
        except Exception as exc:  # сетевые ошибки
            return PriceResult(
                query=query, min_price=None, currency=query.currency,
                provider=self.name, error=f"Ошибка запроса: {exc}",
            )

        if resp.status_code != 200:
            return PriceResult(
                query=query, min_price=None, currency=query.currency,
                provider=self.name,
                error=f"HTTP {resp.status_code} (возможна блокировка Qrator)",
            )

        try:
            data = resp.json()
        except (json.JSONDecodeError, ValueError):
            return PriceResult(
                query=query, min_price=None, currency=query.currency,
                provider=self.name,
                error="Ответ не JSON (вероятно, страница анти-бота Qrator). "
                      "Переключитесь на browser-провайдер.",
            )

        price, count = min_price_from_json(data, self.price_keys)
        if price is None:
            return PriceResult(
                query=query, min_price=None, currency=query.currency,
                provider=self.name, raw_count=0,
                error="В ответе не найдено ценовых полей — проверьте price_keys.",
            )
        return PriceResult(
            query=query, min_price=price, currency=query.currency,
            provider=self.name, raw_count=count,
        )

    def close(self) -> None:
        self.session.close()
