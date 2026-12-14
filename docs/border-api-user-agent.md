# Сбой опроса зоны ожидания: User-Agent

## Что видел пользователь

Бот слал напоминание: «Свежие данные по зоне ожидания не приходят уже три проверки подряд» (выезд из РБ, легковой), каждые 5 минут, пока не нажато «Принято».

## Причина

`https://belarusborder.by/info/checkpoint` обрывает соединение без ответа, если `User-Agent` содержит `QueueMonitorBot/1.0`. Снимок пишется с `parse_ok=False`. После трёх таких проверок включается `outage_alert_active`.

Тот же URL с браузерным `User-Agent` отвечает `200` и JSON (`countCar`, `countTruck`, `countBus`). Проверка 14.12.2026: статус 200, разобрано 21 значение, в том числе легковые по известным пунктам.

## Что изменено

Общий заголовок — `app/scraper/headers.py` (`USER_AGENT`, Chrome на Windows). Его используют:

- `app/scraper/border_api.py` — счётчики зоны ожидания
- `app/scraper/plate_lookup.py` — страница номера
- `app/scraper/checkpoint_brief.py` — сводка пункта
- `app/scraper/fetcher.py` — HTML ГПК

## После выкладки

Первая успешная проверка обнуляет `consecutive_failures`. Уже включённые напоминания о сбое сами не гаснут: `outage_alert_active` снимает только кнопка «Принято» у этого сообщения.
