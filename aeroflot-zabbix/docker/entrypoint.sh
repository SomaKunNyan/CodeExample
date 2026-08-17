#!/bin/sh
# Точка входа контейнера-сборщика:
#   1) подставляет конфиг (свой или встроенный пример),
#   2) при AUTO_PROVISION=true создаёт хост и элементы в Zabbix через API,
#   3) периодически собирает цены и шлёт их в Zabbix.
set -eu

CONFIG_FILE="${CONFIG_FILE:-/app/config.json}"
INTERVAL="${INTERVAL_SECONDS:-21600}"

if [ ! -f "$CONFIG_FILE" ]; then
    echo "Конфиг $CONFIG_FILE не найден — использую встроенный пример."
    cp /app/config.docker.example.json "$CONFIG_FILE"
fi

if [ "${AUTO_PROVISION:-true}" = "true" ]; then
    echo "=== Провижининг Zabbix (хост + элементы) ==="
    python /app/docker/provision_zabbix.py --config "$CONFIG_FILE" \
        || echo "Провижининг не удался — продолжаю (создайте хост/элементы вручную)."
fi

echo "=== Старт цикла сбора, интервал ${INTERVAL}s ==="
while true; do
    echo "--- $(date -u '+%Y-%m-%d %H:%M:%S UTC') сбор цен ---"
    python -m aeroflot_zabbix.cli --config "$CONFIG_FILE" -v \
        || echo "Запуск сбора завершился с ошибкой — повтор через ${INTERVAL}s."
    echo "--- сплю ${INTERVAL}s ---"
    sleep "$INTERVAL"
done
