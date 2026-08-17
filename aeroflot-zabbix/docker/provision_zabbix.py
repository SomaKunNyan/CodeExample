#!/usr/bin/env python3
"""Автосоздание в Zabbix хоста и trapper-элементов под маршруты из config.json.

Идемпотентно: повторный запуск ничего не ломает (существующие объекты
пропускаются). Настраивается через переменные окружения:

    ZABBIX_URL       адрес API (по умолчанию http://zabbix-web:8080/api_jsonrpc.php)
    ZABBIX_USER      логин (по умолчанию Admin)
    ZABBIX_PASSWORD  пароль (по умолчанию zabbix)
    ZABBIX_HOSTGROUP имя группы хостов (по умолчанию Aeroflot)
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aeroflot_zabbix.config import load_config  # noqa: E402

API = os.environ.get("ZABBIX_URL", "http://zabbix-web:8080/api_jsonrpc.php")
USER = os.environ.get("ZABBIX_USER", "Admin")
PASSWORD = os.environ.get("ZABBIX_PASSWORD", "zabbix")
GROUP = os.environ.get("ZABBIX_HOSTGROUP", "Aeroflot")

# Константы Zabbix API
ITEM_TYPE_TRAPPER = 2
VALUE_TYPE_FLOAT = 0


class ZbxError(RuntimeError):
    pass


def call(method: str, params, token: str | None = None):
    headers = {"Content-Type": "application/json-rpc"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
    resp = requests.post(API, json=payload, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise ZbxError(f"{method}: {data['error']}")
    return data["result"]


def wait_api(retries: int = 60, delay: int = 5) -> str:
    last = ""
    for i in range(1, retries + 1):
        try:
            ver = call("apiinfo.version", {})
            print(f"Zabbix API доступен, версия {ver}")
            return ver
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
            print(f"[{i}/{retries}] Жду Zabbix API… ({last})")
            time.sleep(delay)
    raise ZbxError(f"Zabbix API не поднялся вовремя: {last}")


def ensure_group(token: str) -> str:
    res = call("hostgroup.get", {"filter": {"name": [GROUP]}}, token)
    if res:
        return res[0]["groupid"]
    return call("hostgroup.create", {"name": GROUP}, token)["groupids"][0]


def ensure_host(token: str, host: str, groupid: str) -> str:
    res = call("host.get", {"filter": {"host": [host]}}, token)
    if res:
        return res[0]["hostid"]
    created = call(
        "host.create",
        {"host": host, "groups": [{"groupid": groupid}]},  # trapper-хосту интерфейс не нужен
        token,
    )
    return created["hostids"][0]


def ensure_item(token: str, hostid: str, key: str, name: str):
    res = call("item.get", {"hostids": hostid, "filter": {"key_": key}}, token)
    if res:
        return res[0]["itemid"], False
    created = call(
        "item.create",
        {
            "hostid": hostid,
            "name": name,
            "key_": key,
            "type": ITEM_TYPE_TRAPPER,
            "value_type": VALUE_TYPE_FLOAT,
            "units": "RUB",
        },
        token,
    )
    return created["itemids"][0], True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    args = ap.parse_args()

    app = load_config(args.config)

    wait_api()
    token = call("user.login", {"username": USER, "password": PASSWORD})
    print("Авторизация в Zabbix API успешна.")

    groupid = ensure_group(token)
    hostid = ensure_host(token, app.zabbix.host, groupid)
    print(f"Группа '{GROUP}' (id={groupid}); хост '{app.zabbix.host}' (id={hostid}).")

    for q in app.routes:
        key = app.zabbix.item_key(q)
        label = f"Мин. цена {q.origin}-{q.destination} {q.depart_date.isoformat()}"
        if q.return_date:
            label += f"/{q.return_date.isoformat()}"
        itemid, created = ensure_item(token, hostid, key, label)
        print(f"  {'создан ' if created else 'уже есть'}: {key} (id={itemid})")

    print("Провижининг завершён.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"Ошибка провижининга: {exc}", file=sys.stderr)
        sys.exit(1)
