"""Тесты разбора цен и поиска минимума в JSON."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aeroflot_zabbix.providers.util import (  # noqa: E402
    min_price_from_json, parse_money,
)


def test_parse_money_variants():
    assert parse_money("12 490 ₽") == 12490.0
    assert parse_money("12 490 руб.") == 12490.0
    assert parse_money("8990") == 8990.0
    assert parse_money("12.490,50") == 12490.50   # европейский формат
    assert parse_money("12,490.50") == 12490.50   # американский формат
    assert parse_money("от 5 600 ₽") == 5600.0
    assert parse_money("нет цены") is None
    assert parse_money(9990) == 9990.0


def test_min_price_from_json_nested():
    data = {
        "flights": [
            {"id": 1, "fares": [{"price": 15990}, {"price": 12490}]},
            {"id": 2, "fares": [{"amount": 8990}]},
        ],
        "meta": {"currency": "RUB"},
    }
    price, count = min_price_from_json(data)
    assert price == 8990
    assert count == 3


def test_min_price_ignores_nonprice_keys():
    data = {"duration": 120, "seats": 3, "total": 7500}
    price, count = min_price_from_json(data)
    assert price == 7500
    assert count == 1


def test_min_price_none_when_absent():
    price, count = min_price_from_json({"foo": "bar", "n": 5})
    assert price is None
    assert count == 0
