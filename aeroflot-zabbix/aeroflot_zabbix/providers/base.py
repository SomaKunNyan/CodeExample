"""Абстракция провайдера цен на рейсы."""
from __future__ import annotations

import abc

from ..models import PriceResult, SearchQuery


class FlightPriceProvider(abc.ABC):
    """Интерфейс: получить минимальную цену по запросу.

    Реализации инкапсулируют способ получения данных (внутренний HTTP-API,
    headless-браузер и т.д.). Это позволяет менять способ сбора, не трогая
    остальной код (CLI, отправку в Zabbix).
    """

    name: str = "base"

    @abc.abstractmethod
    def get_min_price(self, query: SearchQuery) -> PriceResult:
        """Вернуть PriceResult с минимальной ценой (или ошибкой)."""
        raise NotImplementedError

    def close(self) -> None:
        """Освободить ресурсы (соединения, браузер). По умолчанию — no-op."""
