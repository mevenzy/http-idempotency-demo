# Почему повтор запроса создаёт два заказа

Локальный пример на стандартной библиотеке Python. Сервер слушает только `127.0.0.1`. Данные сохраняются в SQLite. `X-Demo-Drop-Response: yes` имитирует потерю ответа после записи заказа.

## Быстрый прогон

Нужен установленный Python 3.10 или новее. Зависимостей для установки нет. Сначала проверьте `python --version`: команда должна напечатать номер версии. Если в Windows выводится только `Python`, установлен лишь псевдоним из WindowsApps. Установите Python, затем откройте новое окно PowerShell. Если Python доступен через `py`, используйте `py -3 -X utf8 demo.py`. Из каталога проекта запустите:

```powershell
python -X utf8 demo.py
```

Скрипт показывает содержимое таблицы после четырёх сценариев и проверяет ожидаемые результаты. Он использует временную базу.

## Ручная проверка

Запустите сервер в первом окне PowerShell:

```powershell
python -X utf8 server.py
```

Во втором окне выполните запросы:

```powershell
$base = 'http://127.0.0.1:8765'
$cart = '{"cart":["book"]}'
try { Invoke-RestMethod -Uri "$base/naive/orders" -Method Post -ContentType 'application/json' -Body $cart -Headers @{'X-Demo-Drop-Response'='yes'} } catch { 'Ответ потерян после записи' }
Invoke-RestMethod -Uri "$base/naive/orders" -Method Post -ContentType 'application/json' -Body $cart
Invoke-RestMethod -Uri "$base/orders" -Method Get
```

Последний запрос покажет два заказа. Теперь повторите запрос с ключом:

```powershell
$headers = @{'Idempotency-Key'='my-purchase-1'}
Invoke-RestMethod -Uri "$base/orders" -Method Post -ContentType 'application/json' -Body $cart -Headers $headers
Invoke-RestMethod -Uri "$base/orders" -Method Post -ContentType 'application/json' -Body $cart -Headers $headers
Invoke-RestMethod -Uri "$base/orders" -Method Get
```

Оба ответа с ключом содержат один и тот же `order_id`. Второй ответ содержит `replayed: true`. Для конфликта отправьте другой `cart` с тем же ключом и получите HTTP 409. Остановите сервер клавишами Ctrl+C.

Это учебный сервер. Ключ хранится вместе с заказом в одной транзакции. Для производственного API также понадобятся аутентификация, срок хранения ключей, договорённость о составе сравниваемого запроса и правила обработки долгих операций.