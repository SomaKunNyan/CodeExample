"""Browser-провайдер: снимает минимальную цену через headless Chromium (Playwright).

Запасной вариант, когда HTTP-запрос блокируется анти-ботом Qrator: страница
поиска открывается настоящим браузером, JS-проверка проходится, после чего со
страницы результатов считывается минимальная цена.

Требует установки:
    pip install playwright
    playwright install chromium

Точный URL страницы результатов и CSS-селектор блока с ценой нужно один раз
подобрать под текущую вёрстку сайта и вписать в секцию ``browser`` конфига.
"""
from __future__ import annotations

from string import Template
from typing import Any, Dict, List

from ..models import PriceResult, SearchQuery
from .base import FlightPriceProvider
from .util import parse_money

# Шаблон URL результатов поиска. Плейсхолдеры подставляются из запроса.
# Реальный формат уточните в адресной строке после ручного поиска на сайте.
DEFAULT_RESULT_URL = (
    "https://www.aeroflot.ru/sb/app/ru-ru#/search/"
    "${origin}.${destination}.${depart_date}/1-0-0/economy"
)


class AeroflotBrowserProvider(FlightPriceProvider):
    name = "aeroflot-browser"

    def __init__(self, browser_config: Dict[str, Any]):
        cfg = browser_config or {}
        self.url_template: str = cfg.get("url", DEFAULT_RESULT_URL)
        self.price_selector: str = cfg.get("price_selector", "[class*=price]")
        self.wait_selector: str = cfg.get("wait_selector", self.price_selector)
        self.headless: bool = cfg.get("headless", True)
        self.timeout_ms: int = int(cfg.get("timeout_ms", 45000))
        self.date_format: str = cfg.get("date_format", "%d.%m.%Y")
        self.user_agent: str = cfg.get(
            "user_agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        )

    def _url(self, q: SearchQuery) -> str:
        mapping = {
            "origin": q.origin,
            "destination": q.destination,
            "depart_date": q.depart_date.strftime(self.date_format),
            "return_date": q.return_date.strftime(self.date_format) if q.return_date else "",
            "adults": str(q.adults),
        }
        return Template(self.url_template).safe_substitute(mapping)

    def get_min_price(self, query: SearchQuery) -> PriceResult:
        try:
            from playwright.sync_api import TimeoutError as PWTimeout
            from playwright.sync_api import sync_playwright
        except ImportError:
            return PriceResult(
                query=query, min_price=None, currency=query.currency,
                provider=self.name,
                error="Не установлен playwright (pip install playwright && "
                      "playwright install chromium).",
            )

        url = self._url(query)
        prices: List[float] = []
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=self.headless)
                context = browser.new_context(
                    user_agent=self.user_agent, locale="ru-RU"
                )
                page = context.new_page()
                page.goto(url, timeout=self.timeout_ms, wait_until="domcontentloaded")
                try:
                    page.wait_for_selector(self.wait_selector, timeout=self.timeout_ms)
                except PWTimeout:
                    browser.close()
                    return PriceResult(
                        query=query, min_price=None, currency=query.currency,
                        provider=self.name,
                        error="Не дождались появления цен (селектор/URL или блокировка).",
                    )
                texts = page.locator(self.price_selector).all_inner_texts()
                browser.close()
        except Exception as exc:
            return PriceResult(
                query=query, min_price=None, currency=query.currency,
                provider=self.name, error=f"Ошибка браузера: {exc}",
            )

        for t in texts:
            val = parse_money(t)
            if val is not None and val > 0:
                prices.append(val)

        if not prices:
            return PriceResult(
                query=query, min_price=None, currency=query.currency,
                provider=self.name,
                error="На странице не распознано ни одной цены — проверьте price_selector.",
            )
        return PriceResult(
            query=query, min_price=min(prices), currency=query.currency,
            provider=self.name, raw_count=len(prices),
        )
