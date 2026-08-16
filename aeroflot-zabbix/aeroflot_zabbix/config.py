"""Загрузка и валидация конфигурации из JSON."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import SearchQuery


@dataclass
class ZabbixConfig:
    server: str
    port: int = 10051
    host: str = "aeroflot-prices"
    key_prefix: str = "aeroflot.minprice"
    timeout: float = 10.0

    def item_key(self, q: SearchQuery) -> str:
        """Ключ trapper-элемента с параметрами — совместимо с LLD Zabbix."""
        params = [q.origin, q.destination, q.depart_date.isoformat()]
        if q.return_date:
            params.append(q.return_date.isoformat())
        return f"{self.key_prefix}[{','.join(params)}]"


@dataclass
class AppConfig:
    provider: str
    provider_fallback: Optional[str]
    zabbix: ZabbixConfig
    routes: List[SearchQuery]
    raw: Dict[str, Any] = field(default_factory=dict)


def _parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def _parse_route(item: Dict[str, Any]) -> SearchQuery:
    return SearchQuery(
        origin=item["origin"].strip().upper(),
        destination=item["destination"].strip().upper(),
        depart_date=_parse_date(item["depart_date"]),
        return_date=_parse_date(item["return_date"]) if item.get("return_date") else None,
        adults=int(item.get("adults", 1)),
        currency=item.get("currency", "RUB"),
    )


def load_config(path: str | Path) -> AppConfig:
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))

    zbx = data.get("zabbix", {})
    if "server" not in zbx:
        raise ValueError("В конфиге не задан zabbix.server")
    zabbix = ZabbixConfig(
        server=zbx["server"],
        port=int(zbx.get("port", 10051)),
        host=zbx.get("host", "aeroflot-prices"),
        key_prefix=zbx.get("key_prefix", "aeroflot.minprice"),
        timeout=float(zbx.get("timeout", 10.0)),
    )

    routes_raw = data.get("routes", [])
    if not routes_raw:
        raise ValueError("В конфиге не задан ни один маршрут (routes)")
    routes = [_parse_route(r) for r in routes_raw]

    return AppConfig(
        provider=data.get("provider", "http"),
        provider_fallback=data.get("provider_fallback"),
        zabbix=zabbix,
        routes=routes,
        raw=data,
    )
