"""Нативная реализация протокола Zabbix trapper (sender protocol).

Позволяет отправлять значения в Zabbix-сервер/прокси без внешней утилиты
``zabbix_sender``. Совместимо с Zabbix 7.x (в т.ч. 7.4).

Формат заголовка пакета:
    "ZBXD" (4 байта) + flags (1 байт) + datalen (4 байта LE) + reserved (4 байта LE)
затем — JSON-тело запроса в UTF-8.
"""
from __future__ import annotations

import json
import socket
import struct
import time
from dataclasses import dataclass
from typing import Iterable, List, Optional

_ZBX_HEADER = b"ZBXD"
_ZBX_FLAG_PROTOCOL = 0x01


@dataclass
class ZabbixMetric:
    """Одно значение для отправки в trapper-item."""

    host: str
    key: str
    value: str
    clock: Optional[int] = None
    ns: Optional[int] = None

    def to_dict(self) -> dict:
        d = {"host": self.host, "key": self.key, "value": str(self.value)}
        if self.clock is not None:
            d["clock"] = self.clock
            d["ns"] = self.ns if self.ns is not None else 0
        return d


@dataclass
class ZabbixResponse:
    """Разобранный ответ сервера на 'sender data'."""

    response: str
    info: str
    processed: int = 0
    failed: int = 0
    total: int = 0
    seconds_spent: float = 0.0

    @property
    def success(self) -> bool:
        return self.response == "success" and self.failed == 0


def _parse_info(info: str) -> dict:
    """Разбирает строку вида 'processed: 1; failed: 0; total: 1; seconds spent: 0.00'."""
    out: dict = {}
    for part in info.split(";"):
        part = part.strip()
        if ":" not in part:
            continue
        name, _, val = part.partition(":")
        name = name.strip().replace(" ", "_")
        val = val.strip()
        try:
            out[name] = int(val)
        except ValueError:
            try:
                out[name] = float(val)
            except ValueError:
                out[name] = val
    return out


def _encode_packet(payload: bytes) -> bytes:
    header = _ZBX_HEADER + struct.pack("<B", _ZBX_FLAG_PROTOCOL)
    header += struct.pack("<I", len(payload))   # datalen (4 байта LE)
    header += struct.pack("<I", 0)              # reserved (4 байта LE)
    return header + payload


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _read_response(sock: socket.socket) -> dict:
    head = _recv_exact(sock, 5)
    if head[:4] != _ZBX_HEADER:
        raise ZabbixSenderError(f"Некорректный ответ сервера (нет ZBXD): {head!r}")
    flags = head[4]
    if flags & 0x04:  # large packet: 8-байтовые длины
        rest = _recv_exact(sock, 16)
        datalen = struct.unpack("<Q", rest[:8])[0]
    else:
        rest = _recv_exact(sock, 8)
        datalen = struct.unpack("<I", rest[:4])[0]
    body = _recv_exact(sock, datalen)
    if len(body) != datalen:
        raise ZabbixSenderError("Ответ сервера обрезан")
    return json.loads(body.decode("utf-8"))


class ZabbixSenderError(RuntimeError):
    pass


class ZabbixSender:
    """Клиент для отправки значений в trapper-элементы Zabbix."""

    def __init__(self, server: str, port: int = 10051, timeout: float = 10.0):
        self.server = server
        self.port = port
        self.timeout = timeout

    def send(self, metrics: Iterable[ZabbixMetric], with_clock: bool = True) -> ZabbixResponse:
        metrics = list(metrics)
        if not metrics:
            raise ValueError("Список метрик пуст")

        now = int(time.time())
        data = []
        for m in metrics:
            if with_clock and m.clock is None:
                m = ZabbixMetric(m.host, m.key, m.value, clock=now, ns=0)
            data.append(m.to_dict())

        request = {"request": "sender data", "data": data}
        if with_clock:
            request["clock"] = now
            request["ns"] = 0

        payload = json.dumps(request, ensure_ascii=False).encode("utf-8")
        packet = _encode_packet(payload)

        with socket.create_connection((self.server, self.port), timeout=self.timeout) as sock:
            sock.settimeout(self.timeout)
            sock.sendall(packet)
            resp = _read_response(sock)

        info = resp.get("info", "")
        parsed = _parse_info(info)
        return ZabbixResponse(
            response=resp.get("response", ""),
            info=info,
            processed=parsed.get("processed", 0),
            failed=parsed.get("failed", 0),
            total=parsed.get("total", 0),
            seconds_spent=parsed.get("seconds_spent", 0.0),
        )
