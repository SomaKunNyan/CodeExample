"""Модели данных предметной области."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass(frozen=True)
class SearchQuery:
    """Параметры одного поиска: направление и дата вылета."""

    origin: str          # IATA-код аэропорта вылета, напр. "SVO"
    destination: str     # IATA-код аэропорта назначения, напр. "LED"
    depart_date: date    # дата вылета
    return_date: Optional[date] = None  # дата обратного вылета (если round-trip)
    adults: int = 1
    currency: str = "RUB"

    @property
    def slug(self) -> str:
        """Короткий идентификатор запроса — удобно как суффикс ключа Zabbix."""
        base = f"{self.origin}-{self.destination}-{self.depart_date.isoformat()}"
        if self.return_date:
            base += f"-{self.return_date.isoformat()}"
        return base


@dataclass
class PriceResult:
    """Результат поиска минимальной цены по одному запросу."""

    query: SearchQuery
    min_price: Optional[float]           # минимальная цена; None если не найдена
    currency: str = "RUB"
    provider: str = ""                   # какой провайдер вернул значение
    raw_count: int = 0                   # сколько предложений просмотрено
    error: Optional[str] = None          # текст ошибки, если поиск не удался
    extra: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.error is None and self.min_price is not None
