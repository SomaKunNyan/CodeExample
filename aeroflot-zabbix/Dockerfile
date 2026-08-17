# Приложение aeroflot-zabbix на Debian 13 (trixie) + headless Chromium (Playwright).
FROM debian:13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
    PATH=/opt/venv/bin:$PATH

# Базовые пакеты + изолированное venv (Debian 13 — externally managed).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        python3 python3-venv python3-pip ca-certificates tzdata tini \
 && python3 -m venv /opt/venv \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Сначала зависимости — лучше кешируется при пересборке.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
 && python -m playwright install --with-deps chromium

# Код приложения и вспомогательные файлы.
COPY aeroflot_zabbix ./aeroflot_zabbix
COPY config.docker.example.json ./config.docker.example.json
COPY docker/entrypoint.sh docker/provision_zabbix.py ./docker/
RUN chmod +x docker/entrypoint.sh

ENV CONFIG_FILE=/app/config.json \
    INTERVAL_SECONDS=21600 \
    AUTO_PROVISION=true

ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker/entrypoint.sh"]
