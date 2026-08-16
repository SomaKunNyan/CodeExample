"""Точка входа: собрать минимальные цены по маршрутам и отправить в Zabbix.

Запуск:
    python -m aeroflot_zabbix.cli --config config.json
    python -m aeroflot_zabbix.cli --config config.json --dry-run   # без отправки
    python -m aeroflot_zabbix.cli --origin SVO --destination LED \
        --date 2026-09-01 --zabbix-server 127.0.0.1 --dry-run
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from typing import List, Optional

from .config import AppConfig, ZabbixConfig, load_config
from .models import PriceResult, SearchQuery
from .providers import build_provider
from .zabbix_sender import ZabbixMetric, ZabbixSender, ZabbixSenderError


def _collect(app: AppConfig, verbose: bool) -> List[PriceResult]:
    results: List[PriceResult] = []
    primary = build_provider(app.provider, app.raw)
    fallback = (
        build_provider(app.provider_fallback, app.raw)
        if app.provider_fallback else None
    )
    try:
        for q in app.routes:
            res = primary.get_min_price(q)
            if not res.ok and fallback is not None:
                if verbose:
                    print(f"[{q.slug}] основной провайдер: {res.error} → пробую запасной",
                          file=sys.stderr)
                res = fallback.get_min_price(q)
            results.append(res)
            if verbose:
                if res.ok:
                    print(f"[{q.slug}] {res.min_price:.2f} {res.currency} "
                          f"({res.provider}, предложений: {res.raw_count})")
                else:
                    print(f"[{q.slug}] ОШИБКА: {res.error}", file=sys.stderr)
    finally:
        primary.close()
        if fallback is not None:
            fallback.close()
    return results


def _to_metrics(zbx: ZabbixConfig, results: List[PriceResult]) -> List[ZabbixMetric]:
    metrics: List[ZabbixMetric] = []
    for res in results:
        if not res.ok:
            continue  # неуспешные не отправляем — не затираем последнее валидное значение
        key = zbx.item_key(res.query)
        metrics.append(ZabbixMetric(host=zbx.host, key=key, value=f"{res.min_price:.2f}"))
    return metrics


def _build_config_from_args(args: argparse.Namespace) -> AppConfig:
    q = SearchQuery(
        origin=args.origin.upper(),
        destination=args.destination.upper(),
        depart_date=datetime.strptime(args.date, "%Y-%m-%d").date(),
        return_date=(datetime.strptime(args.return_date, "%Y-%m-%d").date()
                     if args.return_date else None),
        adults=args.adults,
        currency=args.currency,
    )
    zabbix = ZabbixConfig(
        server=args.zabbix_server or "127.0.0.1",
        port=args.zabbix_port,
        host=args.zabbix_host,
        key_prefix=args.key_prefix,
    )
    return AppConfig(
        provider=args.provider,
        provider_fallback=args.provider_fallback,
        zabbix=zabbix,
        routes=[q],
        raw={},  # для CLI-режима http/browser берут дефолтные секции
    )


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(
        description="Сбор минимальной цены авиабилетов Aeroflot и отправка в Zabbix 7.4",
    )
    p.add_argument("--config", help="путь к config.json")
    p.add_argument("--dry-run", action="store_true",
                   help="не отправлять в Zabbix, только показать результат")
    p.add_argument("-v", "--verbose", action="store_true")

    # Параметры для запуска без конфига (один маршрут):
    p.add_argument("--origin"); p.add_argument("--destination")
    p.add_argument("--date", help="дата вылета YYYY-MM-DD")
    p.add_argument("--return-date", dest="return_date")
    p.add_argument("--adults", type=int, default=1)
    p.add_argument("--currency", default="RUB")
    p.add_argument("--provider", default="http")
    p.add_argument("--provider-fallback", dest="provider_fallback", default=None)
    p.add_argument("--zabbix-server"); p.add_argument("--zabbix-port", type=int, default=10051)
    p.add_argument("--zabbix-host", default="aeroflot-prices")
    p.add_argument("--key-prefix", default="aeroflot.minprice")

    args = p.parse_args(argv)

    if args.config:
        app = load_config(args.config)
    elif args.origin and args.destination and args.date:
        app = _build_config_from_args(args)
    else:
        p.error("укажите --config ИЛИ (--origin --destination --date)")
        return 2

    results = _collect(app, args.verbose or args.dry_run)
    metrics = _to_metrics(app.zabbix, results)

    ok_count = sum(1 for r in results if r.ok)
    print(f"Получено цен: {ok_count}/{len(results)}")

    if args.dry_run:
        for m in metrics:
            print(f"DRY-RUN → {app.zabbix.host} {m.key} = {m.value}")
        return 0 if ok_count == len(results) else 1

    if not metrics:
        print("Нет валидных значений для отправки в Zabbix.", file=sys.stderr)
        return 1

    sender = ZabbixSender(app.zabbix.server, app.zabbix.port, app.zabbix.timeout)
    try:
        resp = sender.send(metrics)
    except (ZabbixSenderError, OSError) as exc:
        print(f"Ошибка отправки в Zabbix: {exc}", file=sys.stderr)
        return 1

    print(f"Zabbix: {resp.info}")
    if not resp.success:
        return 1
    return 0 if ok_count == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
