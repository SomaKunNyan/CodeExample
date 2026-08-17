"""Провайдеры цен на рейсы и фабрика по имени."""
from __future__ import annotations

from typing import Any, Dict

from .base import FlightPriceProvider


def build_provider(name: str, config: Dict[str, Any]) -> FlightPriceProvider:
    """Создаёт провайдер по имени: 'http' или 'browser'.

    Импорт конкретных реализаций отложенный, чтобы отсутствие requests или
    playwright не мешало использовать другой провайдер.
    """
    name = (name or "http").lower()
    if name in ("http", "aeroflot-http"):
        from .http_provider import AeroflotHttpProvider
        return AeroflotHttpProvider(config.get("http", {}))
    if name in ("browser", "playwright", "aeroflot-browser"):
        from .browser_provider import AeroflotBrowserProvider
        return AeroflotBrowserProvider(config.get("browser", {}))
    raise ValueError(f"Неизвестный провайдер: {name!r} (ожидается 'http' или 'browser')")


__all__ = ["FlightPriceProvider", "build_provider"]
