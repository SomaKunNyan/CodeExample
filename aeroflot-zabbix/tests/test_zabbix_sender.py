"""Тесты протокола Zabbix trapper на локальном mock-сервере."""
import json
import socket
import struct
import threading

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aeroflot_zabbix.zabbix_sender import (  # noqa: E402
    ZabbixMetric, ZabbixSender, _encode_packet, _parse_info,
)


def _run_mock_server(captured: dict, ready: threading.Event, response_info: str):
    """Однократный mock Zabbix-сервера: принимает пакет, парсит, отвечает success."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    captured["port"] = srv.getsockname()[1]
    ready.set()

    conn, _ = srv.accept()
    with conn:
        head = conn.recv(13)  # ZBXD + flag + 4 datalen + 4 reserved
        assert head[:4] == b"ZBXD", "нет сигнатуры ZBXD"
        datalen = struct.unpack("<I", head[5:9])[0]
        body = b""
        while len(body) < datalen:
            body += conn.recv(datalen - len(body))
        captured["request"] = json.loads(body.decode("utf-8"))

        resp_body = json.dumps({"response": "success", "info": response_info}).encode()
        conn.sendall(_encode_packet(resp_body))
    srv.close()


def test_send_single_metric():
    captured = {}
    ready = threading.Event()
    info = "processed: 1; failed: 0; total: 1; seconds spent: 0.000123"
    t = threading.Thread(
        target=_run_mock_server, args=(captured, ready, info), daemon=True
    )
    t.start()
    ready.wait(timeout=5)

    sender = ZabbixSender("127.0.0.1", captured["port"], timeout=5)
    resp = sender.send([ZabbixMetric("aeroflot-prices", "aeroflot.minprice[SVO,LED,2026-09-01]", "12490.00")])
    t.join(timeout=5)

    # Проверяем, что сервер получил корректный запрос
    req = captured["request"]
    assert req["request"] == "sender data"
    assert len(req["data"]) == 1
    item = req["data"][0]
    assert item["host"] == "aeroflot-prices"
    assert item["key"] == "aeroflot.minprice[SVO,LED,2026-09-01]"
    assert item["value"] == "12490.00"
    assert "clock" in item

    # Проверяем разбор ответа
    assert resp.success is True
    assert resp.processed == 1
    assert resp.failed == 0
    assert resp.total == 1


def test_send_multiple_metrics():
    captured = {}
    ready = threading.Event()
    info = "processed: 2; failed: 0; total: 2; seconds spent: 0.000200"
    t = threading.Thread(
        target=_run_mock_server, args=(captured, ready, info), daemon=True
    )
    t.start()
    ready.wait(timeout=5)

    sender = ZabbixSender("127.0.0.1", captured["port"], timeout=5)
    resp = sender.send([
        ZabbixMetric("h", "aeroflot.minprice[SVO,LED,2026-09-01]", "12490"),
        ZabbixMetric("h", "aeroflot.minprice[SVO,AER,2026-09-05]", "8990"),
    ])
    t.join(timeout=5)

    assert len(captured["request"]["data"]) == 2
    assert resp.success is True
    assert resp.total == 2


def test_parse_info():
    parsed = _parse_info("processed: 5; failed: 1; total: 6; seconds spent: 0.5")
    assert parsed["processed"] == 5
    assert parsed["failed"] == 1
    assert parsed["total"] == 6
    assert parsed["seconds_spent"] == 0.5


def test_encode_packet_header():
    payload = b'{"x":1}'
    packet = _encode_packet(payload)
    assert packet[:4] == b"ZBXD"
    assert packet[4] == 0x01
    assert struct.unpack("<I", packet[5:9])[0] == len(payload)
    assert struct.unpack("<I", packet[9:13])[0] == 0
    assert packet[13:] == payload
