# aeroflot-zabbix — минимальная цена билетов Aeroflot → Zabbix 7.4

Инструмент получает **минимальную цену** авиабилетов на **заданное направление и дату**
с `aeroflot.ru` и передаёт значение в **Zabbix 7.4** через нативный протокол
*trapper* (тот же, что использует `zabbix_sender`, но без внешней утилиты).

```
 ┌─────────────┐   цена    ┌──────────────┐  trapper (TCP 10051)  ┌────────────┐
 │ aeroflot.ru │ ────────▶ │ aeroflot_    │ ────────────────────▶ │  Zabbix    │
 │  (HTTP/JS)  │           │ zabbix (CLI) │                       │  server    │
 └─────────────┘           └──────────────┘                       └────────────┘
```

## Почему так, а не «просто API»

У Aeroflot **нет официального публичного API цен**, а сайт закрыт анти-ботом
**Qrator**. Поэтому сбор цены вынесен за интерфейс `FlightPriceProvider` с двумя
реализациями, между которыми можно переключаться в конфиге:

| Провайдер | Как работает | Плюсы | Минусы |
|-----------|--------------|-------|--------|
| `http` (по умолчанию) | Прямой запрос к внутреннему XHR-эндпоинту, снятому из DevTools | Быстрый, лёгкий | Хрупкий: ломается при смене API, может блокироваться Qrator |
| `browser` (запасной) | Открывает страницу поиска в headless Chromium (Playwright), проходит JS-проверку, читает цену со страницы | Надёжнее к блокировкам | Тяжелее, нужен Chromium |

В конфиге можно указать основной провайдер и запасной (`provider_fallback`):
если HTTP упрётся в блокировку/не-JSON, автоматически отработает браузер.

> ⚠️ Оба провайдера требуют **однократной настройки под текущий сайт**:
> точный URL/параметры/заголовки для `http` и URL страницы + CSS-селектор цены
> для `browser`. Как их снять — ниже.

## Установка

```bash
cd aeroflot-zabbix
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# только если будете использовать browser-провайдер:
playwright install chromium
```

## Настройка

Скопируйте пример конфига и отредактируйте:

```bash
cp config.example.json config.json
```

Ключевые секции `config.json`:

```jsonc
{
  "provider": "http",             // основной провайдер: "http" | "browser"
  "provider_fallback": "browser", // запасной (или null)

  "zabbix": {
    "server": "127.0.0.1",        // адрес Zabbix-сервера или прокси
    "port": 10051,                // порт trapper
    "host": "aeroflot-prices",    // имя ХОСТА в Zabbix (регистр важен!)
    "key_prefix": "aeroflot.minprice"
  },

  "routes": [
    { "origin": "SVO", "destination": "LED", "depart_date": "2026-09-01" }
  ]
}
```

Для каждого маршрута формируется ключ Zabbix-элемента:
`aeroflot.minprice[SVO,LED,2026-09-01]`.

### Как снять запрос для `http`-провайдера

1. Откройте `aeroflot.ru`, выполните реальный поиск по нужному направлению/дате.
2. DevTools → вкладка **Network** → фильтр **Fetch/XHR** → найдите запрос,
   в ответе которого есть цены (JSON).
3. Правый клик → *Copy* → *Copy as cURL* — оттуда возьмите **URL**, **метод**,
   **заголовки** (в т.ч. `Cookie`, если нужны) и **параметры/тело**.
4. Впишите их в секцию `http` конфига. В значениях используйте плейсхолдеры
   `${origin}`, `${destination}`, `${depart_date}`, `${adults}`, `${currency}` —
   они подставятся автоматически. `date_format` задаёт формат даты в запросе.

Провайдер `http` **не привязан к схеме ответа**: он рекурсивно ищет минимум по
«ценовым» ключам (`price`, `amount`, `total`, `fare`, …). Список настраивается
через `http.price_keys`.

### Как настроить `browser`-провайдер

1. Выполните поиск на сайте и скопируйте URL страницы результатов — подставьте
   плейсхолдеры так же, как выше (`browser.url`, `date_format`).
2. Через DevTools (иконка «выбрать элемент») найдите CSS-селектор блока с ценой
   и впишите в `browser.price_selector` (по умолчанию `[class*=price]`).

## Быстрый старт в Docker (Debian 13 + Zabbix 7.4 + приложение)

Готовый стек `docker-compose.yml`: PostgreSQL, **Zabbix 7.4** (server + web) и
контейнер-сборщик на **Debian 13** (Python + Chromium/Playwright). Сборщик сам
создаёт в Zabbix хост и trapper-элементы через API и периодически шлёт цены.

```bash
cd aeroflot-zabbix
cp .env.example .env                       # при желании поправьте пароли/интервал
# отредактируйте маршрут/направление в config.docker.example.json
docker compose up -d --build
```

Что произойдёт:

1. Поднимутся БД, Zabbix server (порт **10051**) и веб (порт **8080**).
2. Контейнер `aeroflot-collector` дождётся Zabbix API, **создаст** группу
   `Aeroflot`, хост `aeroflot-prices` и trapper-элементы под маршруты из конфига.
3. Начнёт собирать минимальную цену и слать в Zabbix каждые `INTERVAL_SECONDS`
   (по умолчанию 6 часов).

Проверка:

```bash
docker compose logs -f aeroflot-collector   # видно сбор цены и 'processed: N; failed: 0'
```

Веб-интерфейс: <http://localhost:8080>, логин **Admin** / пароль **zabbix**.
Значения — в *Monitoring → Latest data* (хост `aeroflot-prices`).
Разовый прогон вручную: `docker compose exec aeroflot-collector python -m aeroflot_zabbix.cli --config /app/config.json --dry-run -v`.

Полезное:
- Свой маршрут/направление — правьте `config.docker.example.json` (он монтируется
  в контейнер) и `docker compose restart aeroflot-collector`.
- Сменили пароль Admin в вебе — обновите `ZBX_ADMIN_PASSWORD` в `.env`.
- Тег образа Zabbix `debian-7.4-latest` при недоступности замените в
  `docker-compose.yml` на `ubuntu-7.4-latest` или `alpine-7.4-latest`.

> Сборщику для браузерного провайдера нужен доступ в интернет к `aeroflot.ru`
> с хоста Docker. Проверьте `browser.price_selector` в конфиге под текущую
> вёрстку (см. раздел про `browser`-провайдер).

## Настройка на стороне Zabbix 7.4 (вручную, без Docker)

1. **Импортируйте шаблон**: *Data collection → Templates → Import* → выберите
   `zabbix_template.yaml`. В нём — trapper-элементы и триггеры-примеры
   (порог «дешёвый билет» и «нет данных»).
2. **Создайте хост** с именем **точно** как `zabbix.host` в конфиге
   (напр. `aeroflot-prices`) и привяжите шаблон, либо добавьте элементы вручную:
   - *Тип*: **Zabbix trapper**
   - *Ключ*: `aeroflot.minprice[SVO,LED,2026-09-01]`
   - *Тип значения*: числовой (с плавающей точкой), *Units*: `RUB`
3. Убедитесь, что порт **10051** сервера/прокси доступен с машины, где крутится
   скрипт.

> Имя хоста и ключ элемента в Zabbix должны **побайтово** совпадать с тем, что
> отправляет скрипт, иначе значения будут «unsupported».

## Запуск

```bash
# Проверка без отправки (видно, что нашлось):
python -m aeroflot_zabbix.cli --config config.json --dry-run

# Боевой запуск (собрать и отправить в Zabbix):
python -m aeroflot_zabbix.cli --config config.json -v

# Разовый запуск одного направления без файла конфига:
python -m aeroflot_zabbix.cli \
  --origin SVO --destination LED --date 2026-09-01 \
  --zabbix-server 127.0.0.1 --dry-run
```

Коды возврата: `0` — все цены получены и отправлены; `1` — часть маршрутов не
удалась или ошибка отправки. Неуспешные маршруты **не** отправляются, чтобы не
затирать последнее валидное значение в Zabbix.

## Периодический запуск

**cron** (каждые 6 часов):

```cron
0 */6 * * * cd /opt/aeroflot-zabbix && .venv/bin/python -m aeroflot_zabbix.cli --config config.json >> /var/log/aeroflot-zabbix.log 2>&1
```

**systemd** (см. каталог `deploy/`):

```bash
sudo cp deploy/aeroflot-zabbix.service deploy/aeroflot-zabbix.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now aeroflot-zabbix.timer
```

## Тесты

```bash
pip install pytest
pytest -q
```

Покрыты: протокол Zabbix trapper (на локальном mock-сервере) и разбор/поиск
минимальной цены в JSON.

## Структура

```
aeroflot-zabbix/
├── aeroflot_zabbix/
│   ├── cli.py              # точка входа, оркестрация
│   ├── config.py           # загрузка config.json
│   ├── models.py           # SearchQuery, PriceResult
│   ├── zabbix_sender.py    # нативный протокол Zabbix trapper
│   └── providers/
│       ├── base.py         # интерфейс FlightPriceProvider
│       ├── http_provider.py     # сбор через внутренний XHR-API
│       ├── browser_provider.py  # сбор через Playwright (Chromium)
│       └── util.py         # разбор цен, поиск минимума в JSON
├── config.example.json
├── zabbix_template.yaml    # шаблон для импорта в Zabbix 7.4
├── deploy/                 # systemd unit + timer
└── tests/
```

## Правовая заметка

Автоматический сбор данных с `aeroflot.ru` регулируется условиями использования
сайта. Соблюдайте разумную периодичность запросов (пример настроен на раз в
6 часов) и используйте инструмент только для личного мониторинга.
```
