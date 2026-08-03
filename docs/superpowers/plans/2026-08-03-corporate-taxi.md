# Корпоративное такси — план работ

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** портал открывает сотруднику корпоративную оплату такси ровно на срок командировки, сотрудник заказывает машину в приложении Яндекс Go, совершённые поездки возвращаются в карточку заявки.

**Architecture:** протокол общения с Яндексом изолирован в `integrations/taxi_yandex.py` (единственная точка выхода в сеть), правила — в `services/taxi_access.py`. Подключение встраивается последним шагом в существующую финализацию заявки и дублируется ручным эндпоинтом. Поездки читаются фоновым потоком-демоном одним запросом на всю компанию и раскладываются по заявкам на нашей стороне. Класс машины берётся из уже редактируемой на экране таблицы норм.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, SQLite, `urllib.request` (как в остальных интеграциях, новых зависимостей не добавляем); React 19 + TypeScript + Ant Design 6.

**Спека:** `docs/superpowers/specs/2026-08-03-corporate-taxi-design.md`.

## Global Constraints

- Комментарии в коде и тексты интерфейса — **на русском**.
- Тесты — **отдельные скрипты со счётчиком OK/FAIL, не pytest**. Новый: `backend/test_taxi.py`.
- Запуск тестов (обязателен `PYTHONIOENCODING=utf-8`):
  ```powershell
  Set-Location C:\TravelmartIntegration\backend
  $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
  & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_taxi.py
  ```
- **Прогонять тесты подряд, а не только по одному:** SQLite выдаёт номера удалённых заявок заново, брошенная запись цепляется к чужой заявке следующего теста.
- Токен Яндекса — **только в `.env`**, никогда в коде, в тестах и в git. В сообщениях об ошибках и в журнале токена быть не должно.
- `TAXI_ENABLED=false` по умолчанию: пока ключа нет, портал не делает ни одного сетевого вызова.
- Сбой Яндекса **никогда** не отменяет согласование и оформление заявки.
- Правка интерфейса не видна, пока не выполнен `cd frontend; npm run build`.
- Ветка работы: `feature/corporate-taxi` от текущей `feature/ad-sso`.
- Коммит на задачу, тексты коммитов на русском.

**Отклонение от спеки, согласованное при написании плана.** Спека вводила отдельное поле
`taxi_phone`. В форме заявки **уже есть** поле «Телефон» (`employee_phone`), и два поля для
телефона на одном экране — прямой путь к тому, что номер впишут не туда. Используем
существующее поле; при включённом переключателе такси оно становится обязательным и получает
подсказку «укажите номер, на котором установлен Яндекс Go — на него подключится корпоративная
оплата». Отдельной колонки `taxi_phone` в базе нет.

**Записанные ответы партнёра.** Живого ключа нет, поэтому тесты работают на образцах в
`backend/tests_data/taxi/` (каталог создаётся в Task 1). Образцы составлены по документации
и **могут разойтись с реальностью** — первый живой запуск наверняка потребует правок разбора.

---

### Task 0: Ветка и базовый прогон

- [ ] **Шаг 1: создать ветку**

```bash
cd /c/TravelmartIntegration
git checkout -b feature/corporate-taxi
```

- [ ] **Шаг 2: убедиться, что затрагиваемые тесты зелёные ДО начала**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
foreach ($t in 'test_limits_edit','test_finalize','test_autoapprove') {
  Write-Host "== $t"; & '.\.venv\Scripts\python.exe' "$t.py" | Select-Object -Last 2
}
```

Ожидается: у всех `FAIL: 0`.

---

### Task 1: Клиент API Яндекса и проверка связи

**Files:**
- Create: `backend/app/integrations/taxi_yandex.py`
- Create: `backend/tests_data/taxi/users_list.json`, `backend/tests_data/taxi/orders_list.json`
- Create: `backend/check_taxi.py`
- Modify: `backend/app/core/config.py` (после `LIMITS_EDITORS`)
- Modify: `backend/.env.example`
- Test: `backend/test_taxi.py` (создать)

**Interfaces:**
- Produces: `taxi_yandex.TaxiError`, `taxi_yandex.TaxiRide`, `normalize_phone(raw) -> str | None`, `find_user_by_phone(phone) -> str | None`, `create_user(fullname, phone, email, limit_id) -> str`, `create_limit(title, classes, start, end) -> str`, `attach_limit(user_id, limit_id) -> None`, `list_rides(since, till) -> list[TaxiRide]`, `list_users() -> list[dict]`, `TAXI_CLASSES: dict[str, str]`.

- [ ] **Шаг 1: написать падающий тест**

Создать `backend/test_taxi.py`:

```python
# -*- coding: utf-8 -*-
"""Тесты корпоративного такси: разбор ответов Яндекса, подключение доступа, поездки.
Живого ключа нет — работаем на записанных образцах. Запуск: python test_taxi.py"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401
from app.core.config import settings
settings.ONEC_ENABLED = False

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

print("\n--- 1. Телефон приводится к единому виду ---")
from app.integrations.taxi_yandex import normalize_phone, TAXI_CLASSES

for raw in ("8 (911) 034-34-81", "+7 911 034 34 81", "79110343481", "8-911-034-34-81"):
    got = normalize_phone(raw)
    check(f"«{raw}» → +79110343481", got == "+79110343481", got)
check("пустой телефон → ничего", normalize_phone("") is None)
check("мусор вместо телефона → ничего", normalize_phone("нет телефона") is None)
check("короткий номер не принимается", normalize_phone("+7911") is None)

print("\n--- 2. Известные классы машин ---")
check("эконом и комфорт известны", "econom" in TAXI_CLASSES and "comfort" in TAXI_CLASSES)
check("у каждого класса есть русское название",
      all(isinstance(v, str) and v for v in TAXI_CLASSES.values()))

print("\n--- 3. Разбор поездок из ответа партнёра ---")
import json
from pathlib import Path
from app.integrations.taxi_yandex import parse_rides

sample = json.loads(Path("tests_data/taxi/orders_list.json").read_text(encoding="utf-8"))
rides = parse_rides(sample)
check("разобрано три поездки", len(rides) == 3, str(len(rides)))
done = [r for r in rides if r.cost is not None]
check("у завершённой поездки есть стоимость", done and done[0].cost == 540.0,
      str(done and done[0].cost))
active = [r for r in rides if r.cost is None]
check("незавершённая поездка приходит без стоимости и не ломает разбор", len(active) == 1)
check("адреса разобраны",
      rides[0].source and rides[0].destination, f"{rides[0].source} → {rides[0].destination}")
check("сотрудник у поездки известен", all(r.user_id for r in rides))

print("\n--- 4. При выключенном такси в сеть не ходим ---")
from app.integrations import taxi_yandex
settings.TAXI_ENABLED = False
check("поиск по телефону возвращает «ничего»", taxi_yandex.find_user_by_phone("+79110343481") is None)
check("список поездок пуст", taxi_yandex.list_rides(None, None) == [])

print(f"\nИТОГО: OK: {ok}, FAIL: {fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
& '.\.venv\Scripts\python.exe' test_taxi.py
```

Ожидается: `ModuleNotFoundError: No module named 'app.integrations.taxi_yandex'`.

- [ ] **Шаг 3: записанные образцы ответов**

Создать `backend/tests_data/taxi/orders_list.json`:

```json
{
  "orders": [
    {
      "id": "d1f4a1b2c3d4e5f60718293a4b5c6d7e",
      "user_id": "u-100",
      "class": "econom",
      "status": "complete",
      "due_date": "2026-09-10T07:30:00+03:00",
      "finished_date": "2026-09-10T08:05:00+03:00",
      "cost": 540.0,
      "cost_with_vat": 648.0,
      "source": {"fullname": "Москва, Ленинградский вокзал", "geopoint": [37.6549, 55.7767]},
      "destination": {"fullname": "Москва, улица Тверская, 1", "geopoint": [37.6117, 55.7580]}
    },
    {
      "id": "aa11bb22cc33dd44ee55ff6677889900",
      "user_id": "u-100",
      "class": "comfort",
      "status": "driving",
      "due_date": "2026-09-12T19:10:00+03:00",
      "source": {"fullname": "Казань, улица Баумана, 3", "geopoint": [49.1221, 55.7887]},
      "destination": {"fullname": "Казань, аэропорт", "geopoint": [49.2786, 55.6062]}
    },
    {
      "id": "99887766554433221100aabbccddeeff",
      "user_id": "u-777",
      "class": "econom",
      "status": "complete",
      "due_date": "2026-09-11T12:00:00+03:00",
      "finished_date": "2026-09-11T12:25:00+03:00",
      "cost": 310.0,
      "cost_with_vat": 372.0,
      "source": {"fullname": "Москва, улица Правды, 8", "geopoint": [37.5828, 55.7869]},
      "destination": {"fullname": "Москва, Павелецкий вокзал", "geopoint": [37.6389, 55.7297]}
    }
  ]
}
```

Создать `backend/tests_data/taxi/users_list.json`:

```json
{
  "items": [
    {"id": "u-100", "fullname": "Антипов Степан Александрович",
     "phone": "+79110343481", "email": "antipov@medfarmu.ru",
     "is_active": true, "is_deleted": false},
    {"id": "u-777", "fullname": "Морозова Ульяна Сергеевна",
     "phone": "+79110000001", "email": "morozova@medfarmu.ru",
     "is_active": true, "is_deleted": false}
  ],
  "cursor": null
}
```

- [ ] **Шаг 4: настройки**

В `backend/app/core/config.py` сразу после `LIMITS_EDITORS` добавить:

```python
    # --- Корпоративное такси (Яндекс Такси Бизнес) ---
    # Портал НЕ заказывает машину: он открывает сотруднику корпоративную оплату на срок
    # командировки, заказ тот делает в приложении Яндекс Go.
    TAXI_ENABLED: bool = False
    TAXI_TOKEN: str = ""                 # OAuth-токен кабинета — только в .env
    TAXI_CLIENT_ID: str = ""             # нужен, если у учётки несколько кабинетов; пусто = не слать
    TAXI_BASE_URL: str = "https://b2b-api.go.yandex.ru/integration/2.0"
    TAXI_TIMEOUT: int = 30
    TAXI_POLL_SECONDS: int = 900         # как часто читать поездки (они не горят)
```

В `backend/.env.example` дописать в конец:

```
# Корпоративное такси (Яндекс Такси Бизнес). Пока ключа нет — оставить false.
TAXI_ENABLED=false
TAXI_TOKEN=
TAXI_CLIENT_ID=
```

- [ ] **Шаг 5: клиент**

Создать `backend/app/integrations/taxi_yandex.py`:

```python
"""Общение с API Яндекс Такси Бизнес — ЕДИНСТВЕННАЯ точка выхода в их сеть.

Портал не заказывает машину и не тратит деньги. Он умеет ровно три вещи: завести
сотрудника в кабинете, выдать ему лимит (какие классы машин и на какие даты) и прочитать
совершённые поездки. Заказ сотрудник делает в приложении Яндекс Go.

Документация: https://taxi__business-api.docs-viewer.yandex.ru/ru/ (прочитана 03.08.2026).
Живьём НЕ проверено — ключа ещё нет; первый запуск наверняка потребует правок разбора.
"""
import json
import logging
import re
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import date, datetime

from app.core.config import settings

log = logging.getLogger("portal.taxi")


class TaxiError(Exception):
    """Ошибка при общении с Яндексом. Текст пишется для человека: он попадёт в карточку
    заявки, а не только в технический журнал."""


class TaxiConflict(TaxiError):
    """Телефон уже занят — партнёр вернул идентификатор существующего сотрудника.
    Это штатный путь, а не сбой: такого сотрудника мы просто используем."""

    def __init__(self, detail: dict):
        self.existing_user_id = (detail.get("extra") or {}).get("conflict_user_id")
        super().__init__(detail.get("message") or "Такой телефон в кабинете уже есть.")


# Классы машин, которые портал знает. Свободный ввод не принимаем: неизвестное слово
# Яндекс отвергнет уже в момент создания лимита, и человек увидит невнятную ошибку.
TAXI_CLASSES = {
    "econom": "эконом",
    "comfort": "комфорт",
    "comfortplus": "комфорт+",
    "business": "бизнес",
    "minivan": "минивэн",
}


@dataclass
class TaxiRide:
    """Одна поездка из ответа партнёра."""
    order_id: str
    user_id: str
    started_at: datetime | None
    finished_at: datetime | None
    source: str
    destination: str
    tariff: str
    status: str
    cost: float | None       # None, пока поездка не завершена — цена приходит по окончании


_PHONE_DIGITS = re.compile(r"\D+")


def normalize_phone(raw: str | None) -> str | None:
    """«8 (911) 034-34-81» и «+7 911 034 34 81» → «+79110343481».

    Приведение живёт в ОДНОМ месте намеренно: если один и тот же номер попадёт к Яндексу
    в двух видах, один и тот же человек заведётся в кабинете дважды — со вторым лимитом,
    о котором никто не знает.
    """
    digits = _PHONE_DIGITS.sub("", raw or "")
    if len(digits) == 11 and digits[0] in ("7", "8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    else:
        return None
    return "+" + digits


def _call(method: str, path: str, *, body: dict | None = None,
          params: str = "", idempotency: bool = False) -> dict:
    """Запрос к Яндексу. В отличие от Демлинка ошибку НЕ глотаем: причину должен увидеть
    человек в карточке заявки («не указан телефон», «номер занят»), иначе он останется
    с молчаливой красной плашкой."""
    if not settings.TAXI_ENABLED:
        raise TaxiError("Корпоративное такси выключено в настройках портала.")
    if not settings.TAXI_TOKEN:
        raise TaxiError("Не задан ключ доступа к кабинету Яндекс Такси.")

    url = f"{settings.TAXI_BASE_URL}{path}{params}"
    headers = {"Authorization": f"Bearer {settings.TAXI_TOKEN}",
               "Content-Type": "application/json"}
    if settings.TAXI_CLIENT_ID:
        headers["X-YaTaxi-Selected-Corp-Client-Id"] = settings.TAXI_CLIENT_ID
    if idempotency:
        # Повторно отправленный запрос не должен создавать вторую сущность — партнёр
        # различает их по этому заголовку.
        headers["X-Idempotency-Token"] = str(uuid.uuid4())

    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=settings.TAXI_TIMEOUT) as answer:
            raw = answer.read().decode("utf-8")
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read().decode("utf-8"))
        except Exception:  # noqa: BLE001 — тело ошибки может быть не JSON, это не повод падать
            detail = {}
        if exc.code == 400 and isinstance(detail, dict):
            # Занятый телефон — штатный путь, а не сбой: партнёр возвращает существующего
            # сотрудника. Пробрасываем как есть, решение принимает вызывающий.
            raise TaxiConflict(detail) from exc
        # В текст ошибки НЕ кладём url и заголовки: там ключ доступа.
        raise TaxiError(f"Яндекс Такси ответил ошибкой {exc.code}: "
                        f"{(detail or {}).get('message') or 'подробностей нет'}") from exc
    except Exception as exc:  # noqa: BLE001
        raise TaxiError(f"Не удалось связаться с Яндекс Такси: {exc}") from exc


def find_user_by_phone(phone: str) -> str | None:
    """Идентификатор сотрудника в кабинете по номеру телефона; None — если его там нет."""
    if not settings.TAXI_ENABLED:
        return None
    try:
        answer = _call("POST", "/users/by_phone", body={"phone": phone})
    except TaxiError:
        return None      # нет так нет: вызывающий заведёт сотрудника
    return answer.get("id")


def list_users() -> list[dict]:
    """Весь список сотрудников кабинета (постранично). Нужен служебному check_taxi.py."""
    if not settings.TAXI_ENABLED:
        return []
    users, cursor = [], None
    while True:
        params = f"?limit=100{'&cursor=' + cursor if cursor else ''}"
        answer = _call("GET", "/users", params=params)
        users.extend(answer.get("items") or [])
        cursor = answer.get("cursor")
        if not cursor:
            return users


def create_limit(title: str, classes: list[str], start: date, end: date) -> str:
    """Лимит на одну командировку: какие классы машин и на какие даты."""
    body = {
        "title": title,
        "service": "taxi",
        "categories": classes,
        "time_restrictions": [{
            "type": "range_date",
            "start_date": f"{start.isoformat()}T00:00:00",
            "end_date": f"{end.isoformat()}T23:59:59",
        }],
    }
    answer = _call("POST", "/limit", body=body, idempotency=True)
    limit_id = answer.get("id")
    if not limit_id:
        raise TaxiError("Яндекс Такси не вернул идентификатор лимита.")
    return limit_id


def create_user(fullname: str, phone: str, email: str | None, limit_id: str) -> str:
    """Завести сотрудника в кабинете. Телефон занят → отдаём существующего."""
    body = {"fullname": fullname, "phone": phone, "is_active": True,
            "limits": [{"limit_id": limit_id, "service": "taxi"}]}
    if email:
        body["email"] = email
    try:
        answer = _call("POST", "/users", body=body, idempotency=True)
    except TaxiConflict as exc:
        if exc.existing_user_id:
            return exc.existing_user_id
        raise
    user_id = answer.get("id")
    if not user_id:
        raise TaxiError("Яндекс Такси не вернул идентификатор сотрудника.")
    return user_id


def attach_limit(user_id: str, limit_id: str) -> None:
    """Привязать лимит к уже существующему сотруднику."""
    _call("PATCH", "/users", params=f"?user_id={user_id}",
          body={"is_active": True, "limits": [{"limit_id": limit_id, "service": "taxi"}]})


def parse_rides(answer: dict) -> list[TaxiRide]:
    """Ответ со списком поездок → наши записи. Разбор не падает на пропущенном поле:
    состав ответа партнёра вживую не проверен, и одна незнакомая поездка не должна
    ронять весь опрос."""
    def when(value):
        try:
            return datetime.fromisoformat(value) if value else None
        except ValueError:
            return None

    rides = []
    for item in (answer.get("orders") or []):
        try:
            rides.append(TaxiRide(
                order_id=str(item.get("id") or ""),
                user_id=str(item.get("user_id") or ""),
                started_at=when(item.get("due_date")),
                finished_at=when(item.get("finished_date")),
                source=((item.get("source") or {}).get("fullname") or ""),
                destination=((item.get("destination") or {}).get("fullname") or ""),
                tariff=str(item.get("class") or ""),
                status=str(item.get("status") or ""),
                cost=float(item["cost"]) if item.get("cost") is not None else None,
            ))
        except Exception as exc:  # noqa: BLE001
            log.warning("Поездка не разобрана, пропущена: %s", exc)
    return rides


def list_rides(since: datetime | None, till: datetime | None) -> list[TaxiRide]:
    """Поездки компании за период. Партнёр не умеет фильтровать по сотруднику —
    раскладываем по заявкам на своей стороне (см. services/taxi_rides.py)."""
    if not settings.TAXI_ENABLED:
        return []
    params = "?limit=100"
    if since:
        params += f"&since_datetime={since.isoformat()}"
    if till:
        params += f"&till_datetime={till.isoformat()}"
    return parse_rides(_call("GET", "/orders/list", params=params))
```

- [ ] **Шаг 6: служебная проверка связи**

Создать `backend/check_taxi.py`:

```python
# -*- coding: utf-8 -*-
"""Проверка связи с кабинетом Яндекс Такси. НИЧЕГО не меняет и не заказывает.

Запуск из папки backend:  .venv\\Scripts\\python.exe check_taxi.py
"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from app.core.config import settings
from app.integrations import taxi_yandex
from app.models.db import SessionLocal
from app.models.models import User

if not settings.TAXI_TOKEN:
    print("Ключ не задан (TAXI_TOKEN в backend/.env) — проверять нечего.")
    sys.exit(1)

settings.TAXI_ENABLED = True     # для проверки включаем локально, в .env не трогаем
try:
    users = taxi_yandex.list_users()
except taxi_yandex.TaxiError as exc:
    print("Кабинет не ответил:", exc)
    sys.exit(1)

print(f"Кабинет отвечает. Сотрудников в нём: {len(users)}")
by_email = {(u.get("email") or "").lower(): u for u in users if u.get("email")}
db = SessionLocal()
ours = db.query(User).all()
found = [u for u in ours if u.email.lower() in by_email]
print(f"Наших учётных записей: {len(ours)}, из них есть в кабинете: {len(found)}")
for u in found[:10]:
    print("   ", u.full_name, "|", u.email)
missing = [u for u in ours if u.email.lower() not in by_email]
if missing:
    print(f"Нет в кабинете: {len(missing)} — их портал заведёт сам при первой командировке.")
```

- [ ] **Шаг 7: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_taxi.py
```

Ожидается: `ИТОГО: OK: 15, FAIL: 0`.

- [ ] **Шаг 8: коммит**

```bash
git add backend/app/integrations/taxi_yandex.py backend/app/core/config.py backend/.env.example backend/check_taxi.py backend/test_taxi.py backend/tests_data/taxi
git commit -m "feat(такси): клиент API Яндекса и проверка связи, в сеть не ходим без ключа"
```

---

### Task 2: Класс машины в нормах

**Files:**
- Modify: `backend/app/models/models.py` (класс `LimitRule`)
- Modify: `backend/app/main.py` (мини-миграция)
- Modify: `backend/app/services/limits.py` (`DEFAULT_RULES`, `load_rules`)
- Modify: `backend/app/api/limits.py` (чтение, сохранение, проверка, журнал)
- Modify: `backend/app/schemas/schemas.py` (`LimitRuleIn`)
- Modify: `frontend/src/pages/LimitsTab.tsx`
- Test: `backend/test_taxi.py` (дописать блок 5), `backend/test_limits_edit.py` (поправить)

**Interfaces:**
- Consumes: `taxi_yandex.TAXI_CLASSES` (Task 1).
- Produces: `LimitRule.taxi_classes: str`, `limits.taxi_classes_for(db, category) -> list[str]`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_taxi.py` перед строкой `print(f"\nИТОГО...")`:

```python
print("\n--- 5. Класс машины по категории сотрудника ---")
from app.models.db import SessionLocal
from app.models.models import Employee, LimitRule
from app.services.limits import taxi_classes_for

db = SessionLocal()
check("у рядового сотрудника — эконом",
      taxi_classes_for(db, Employee.CAT_STAFF) == ["econom"],
      str(taxi_classes_for(db, Employee.CAT_STAFF)))
check("у руководства — несколько классов",
      len(taxi_classes_for(db, Employee.CAT_MANAGEMENT)) >= 2,
      str(taxi_classes_for(db, Employee.CAT_MANAGEMENT)))
check("у генерального директора ограничения нет",
      taxi_classes_for(db, Employee.CAT_GENDIR) == [],
      str(taxi_classes_for(db, Employee.CAT_GENDIR)))

# Пропавшая строка норм не должна открывать бизнес-класс
staff = db.get(LimitRule, Employee.CAT_STAFF)
db.delete(staff); db.commit()
check("нет строки норм → самый строгий класс, а не «без ограничения»",
      taxi_classes_for(db, Employee.CAT_STAFF) == ["econom"],
      str(taxi_classes_for(db, Employee.CAT_STAFF)))
from app.services.seed import seed_limits
seed_limits(db)
```

- [ ] **Шаг 2: убедиться, что тест падает**

Ожидается: `ImportError: cannot import name 'taxi_classes_for' from 'app.services.limits'`.

- [ ] **Шаг 3: колонка в таблице норм**

В `backend/app/models/models.py`, в класс `LimitRule`, после `spb_rail` добавить:

```python
    # Разрешённые классы машин корпоративного такси, через запятую (коды Яндекса).
    # Пусто = ограничения нет (так у генерального директора).
    taxi_classes: Mapped[str] = mapped_column(String(200), default="econom")
```

В `backend/app/main.py`, в блок мини-миграций (рядом с `ALTER TABLE requests ...`), добавить:

```python
    _safe_exec(_conn, "ALTER TABLE limit_rules ADD COLUMN taxi_classes VARCHAR(200) DEFAULT 'econom'")
```

- [ ] **Шаг 4: значения по умолчанию и чтение**

В `backend/app/services/limits.py` в `DEFAULT_RULES` добавить ключ каждой категории:

```python
DEFAULT_RULES = {
    Employee.CAT_MANAGEMENT: {
        "air_max": "эконом", "rail_max": "св",
        "hotel_msk": 10000, "hotel_region": 8000, "spb_rail": 13200,
        "taxi_classes": "econom,comfort,comfortplus",
    },
    Employee.CAT_LEAD: {
        "air_max": "эконом", "rail_max": "св",
        "hotel_msk": 10000, "hotel_region": 8000, "spb_rail": 11000,
        "taxi_classes": "econom,comfort",
    },
    Employee.CAT_STAFF: {
        "air_max": "эконом", "rail_max": "купе",
        "hotel_msk": 7600, "hotel_region": 6100, "spb_rail": None,
        "taxi_classes": "econom",
    },
}
```

Там же добавить функцию (рядом с `load_rules`):

```python
def taxi_classes_for(db: Session, category: str) -> list[str]:
    """Какие классы машин разрешены сотруднику этой категории.

    Пустой список = ограничения нет (генеральный директор). Если строки норм в базе нет —
    отдаём САМЫЙ СТРОГИЙ класс, а не «без ограничения»: ошибка в справочнике не должна
    открывать бизнес-класс. Это то же правило, что и у проверки лимитов, где пропавшая
    строка даёт «проверьте вручную», а не «проверка не нужна».
    """
    if category == Employee.CAT_GENDIR:
        return []
    row = db.get(LimitRule, category)
    if row is None:
        log.warning("Нет норм для категории %r — класс такси взят самый строгий", category)
        return ["econom"]
    return [c.strip() for c in (row.taxi_classes or "").split(",") if c.strip()]
```

Строку `load_rules` дополнить полем, чтобы словарь норм оставался полным:

```python
    return {r.category: {"air_max": r.air_max, "rail_max": r.rail_max,
                         "hotel": {"msk": r.hotel_msk, "region": r.hotel_region},
                         "spb_rail": r.spb_rail, "taxi_classes": r.taxi_classes}
            for r in rows}
```

- [ ] **Шаг 5: экран и эндпоинты норм**

В `backend/app/schemas/schemas.py`, в `LimitRuleIn`, добавить поле:

```python
    taxi_classes: str = ""      # коды классов через запятую; пусто = без ограничения
```

В `backend/app/api/limits.py`:

- в `FIELD_TITLES` добавить `"taxi_classes": "класс такси"`;
- в `get_limits` в словарь каждой строки добавить `"taxi_classes": r.taxi_classes`,
  а в строку генерального директора — `"taxi_classes": None`;
- в ответ `get_limits` добавить справочник классов, чтобы экран и сервер не разошлись:

```python
        "taxi_classes_all": [{"code": c, "title": t} for c, t in TAXI_CLASSES.items()],
```

  (импорт: `from app.integrations.taxi_yandex import TAXI_CLASSES`);
- в `save_limits`, в цикл проверки, добавить:

```python
        for code in [c.strip() for c in (item.taxi_classes or "").split(",") if c.strip()]:
            if code not in TAXI_CLASSES:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    f"Класс такси «{code}» портал не знает. "
                                    f"Допустимо: {', '.join(TAXI_CLASSES)}.")
```

- в цикле сохранения добавить `"taxi_classes"` в перечень полей и показывать его
  в журнале по-русски:

```python
        for field in ("air_max", "rail_max", "hotel_msk", "hotel_region", "spb_rail",
                      "taxi_classes"):
```

  а при подготовке текста изменения — перевести коды в русские названия:

```python
            if field == "taxi_classes":
                to_ru = lambda v: ", ".join(TAXI_CLASSES.get(c.strip(), c.strip())
                                            for c in (v or "").split(",") if c.strip()) \
                                  or "без ограничения"
                shown_old, shown_new = to_ru(old), to_ru(new)
```

В `frontend/src/pages/LimitsTab.tsx`:

- в интерфейс `Rule` добавить `taxi_classes: string | null`, в `LimitsView` —
  `taxi_classes_all: { code: string; title: string }[]`;
- добавить колонку множественного выбора:

```tsx
    { title: 'Класс такси', width: 220,
      render: (_: unknown, r: Rule) => !r.checked
        ? <Typography.Text type="secondary">без ограничения</Typography.Text>
        : (
          <Select mode="multiple" style={{ minWidth: 200 }} disabled={!editable}
            placeholder="без ограничения"
            value={(r.taxi_classes || '').split(',').filter(Boolean)}
            options={view.taxi_classes_all.map((c) => ({ value: c.code, label: c.title }))}
            onChange={(v: string[]) => set(r.category, 'taxi_classes', v.join(','))} />
        ) },
```

- в теле сохранения (`save`) добавить `taxi_classes: r.taxi_classes || ''`.

- [ ] **Шаг 6: поправить существующий тест норм**

В `backend/test_limits_edit.py`, в функции `_payload`, добавить поле в конструктор
`LimitRuleIn`, иначе сохранение будет затирать классы такси пустым значением:

```python
        rules.append(LimitRuleIn(category=cat, air_max=r.air_max, rail_max=r.rail_max,
                                 hotel_msk=r.hotel_msk, hotel_region=r.hotel_region,
                                 spb_rail=r.spb_rail, taxi_classes=r.taxi_classes or ""))
```

- [ ] **Шаг 7: тесты и сборка**

```powershell
& '.\.venv\Scripts\python.exe' test_taxi.py
& '.\.venv\Scripts\python.exe' test_limits_edit.py
Set-Location C:\TravelmartIntegration\frontend; npm run build
```

Ожидается: оба теста `FAIL: 0`, сборка `✓ built in …`.

- [ ] **Шаг 8: коммит**

```bash
git add backend/app/models/models.py backend/app/main.py backend/app/services/limits.py backend/app/api/limits.py backend/app/schemas/schemas.py backend/test_limits_edit.py backend/test_taxi.py frontend/src/pages/LimitsTab.tsx
git commit -m "feat(такси): разрешённый класс машины задаётся в нормах и правится на экране"
```

---

### Task 3: Подключение доступа

**Files:**
- Create: `backend/app/services/taxi_access.py`
- Modify: `backend/app/models/models.py` (поля заявки), `backend/app/main.py` (мини-миграция)
- Modify: `backend/app/services/booking_finalize.py` (последний шаг оформления)
- Modify: `backend/app/api/requests.py` (эндпоинт ручного подключения)
- Modify: `backend/app/schemas/schemas.py` (`RequestCreateIn`, `RequestOut`)
- Test: `backend/test_taxi.py` (дописать блок 6)

**Interfaces:**
- Consumes: `taxi_yandex.*` (Task 1), `limits.taxi_classes_for` (Task 2).
- Produces: `taxi_access.connect_taxi(db, req, actor) -> dict`, поля заявки `taxi_wanted`, `taxi_user_id`, `taxi_limit_id`, `taxi_status`, `taxi_error`, `taxi_orders`; эндпоинт `POST /api/requests/{id}/taxi/connect`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_taxi.py`:

```python
print("\n--- 6. Подключение доступа ---")
from datetime import date, timedelta
from unittest.mock import patch
from app.models.models import Request, Stage, User, Role
from app.schemas.schemas import RequestCreateIn
from app.api.requests import create_request
from app.services.taxi_access import connect_taxi
from fastapi import HTTPException

director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
hr = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
d1 = date.today() + timedelta(days=5); d2 = d1 + timedelta(days=3)
created = []

def _make(taxi=True, phone="8 (911) 034-34-81", who="Антипов Степан Александрович"):
    out = create_request(RequestCreateIn(
        employee_name=who, employee_phone=phone, payer="МФД",
        destination_city="Казань", date_start=d1, date_end=d2,
        purpose="Решение рабочих вопросов", trip_composition="билеты и отель",
        transport_type="ж/д", transport_class="купе",
        transport_cost=6000, accommodation_cost=5000, taxi_wanted=taxi), db, hr)
    created.append(out["id"])
    return db.get(Request, out["id"])

settings.TAXI_ENABLED = True
calls = {}
def _fake_limit(title, classes, start, end):
    calls["classes"], calls["start"], calls["end"] = classes, start, end
    return "lim-1"
def _fake_create_user(fullname, phone, email, limit_id):
    calls["phone"], calls["limit"] = phone, limit_id
    return "u-100"

with patch("app.services.taxi_access.taxi.create_limit", _fake_limit), \
     patch("app.services.taxi_access.taxi.find_user_by_phone", lambda p: None), \
     patch("app.services.taxi_access.taxi.create_user", _fake_create_user):
    r = _make()
    res = connect_taxi(db, r, hr); db.commit()

check("доступ подключён", r.taxi_status == "подключено", f"{r.taxi_status} / {r.taxi_error}")
check("сотрудник записан", r.taxi_user_id == "u-100", r.taxi_user_id)
check("телефон приведён к единому виду", calls.get("phone") == "+79110343481", calls.get("phone"))
check("классы взяты по категории сотрудника", calls.get("classes") == ["econom"], str(calls.get("classes")))
check("лимит выдан с запасом в сутки с каждой стороны",
      calls.get("start") == d1 - timedelta(days=1) and calls.get("end") == d2 + timedelta(days=1),
      f"{calls.get('start')} — {calls.get('end')}")

# повторный вызов не создаёт второй лимит
calls.clear()
with patch("app.services.taxi_access.taxi.create_limit", _fake_limit):
    connect_taxi(db, r, hr); db.commit()
check("повторное подключение не создаёт второй лимит", "classes" not in calls, str(calls))

# сотрудник не просил такси — не подключаем
r2 = _make(taxi=False)
connect_taxi(db, r2, hr); db.commit()
check("не просил такси — ничего не делаем", r2.taxi_status == "не требуется", r2.taxi_status)

# телефон не указан
r3 = _make(phone=None)
connect_taxi(db, r3, hr); db.commit()
check("нет телефона → понятная ошибка", r3.taxi_status == "ошибка" and "телефон" in (r3.taxi_error or "").lower(),
      f"{r3.taxi_status} / {r3.taxi_error}")

# сбой Яндекса не отменяет заявку
from app.integrations.taxi_yandex import TaxiError
r4 = _make()
def _boom(*a, **k): raise TaxiError("кабинет недоступен")
with patch("app.services.taxi_access.taxi.create_limit", _boom):
    connect_taxi(db, r4, hr); db.commit()
check("сбой Яндекса → ошибка в заявке, а не исключение наружу",
      r4.taxi_status == "ошибка" and "кабинет недоступен" in (r4.taxi_error or ""),
      f"{r4.taxi_status} / {r4.taxi_error}")

# занятый телефон — берём существующего сотрудника
from app.integrations.taxi_yandex import TaxiConflict
r5 = _make()
def _conflict(*a, **k):
    raise TaxiConflict({"message": "занято", "extra": {"conflict_user_id": "u-555"}})
with patch("app.services.taxi_access.taxi.create_limit", _fake_limit), \
     patch("app.services.taxi_access.taxi.find_user_by_phone", lambda p: None), \
     patch("app.services.taxi_access.taxi.create_user", _conflict), \
     patch("app.services.taxi_access.taxi.attach_limit", lambda u, l: calls.update(attached=(u, l))):
    connect_taxi(db, r5, hr); db.commit()
check("телефон занят → берём существующего сотрудника",
      r5.taxi_user_id == "u-555" and r5.taxi_status == "подключено",
      f"{r5.taxi_user_id} / {r5.taxi_status}")

print("\n--- 6б. Кто может подключить вручную ---")
from app.api.requests import connect_taxi_endpoint
from app.schemas.schemas import TaxiConnectIn

traveler = User(full_name="Антипов Степан Александрович", email="tmp.antipov@medfarmu.ru",
                role=Role.EMPLOYEE, password_hash="x")
db.add(traveler); db.commit()
r6 = _make(taxi=False)

def _fails(fn, code):
    try:
        fn(); return False
    except HTTPException as exc:
        return exc.status_code == code

check("посторонний сотрудник не подключает чужое такси",
      _fails(lambda: connect_taxi_endpoint(r6.id, TaxiConnectIn(phone="+79110343481"),
                                           db, hr), 403))
with patch("app.services.taxi_access.taxi.create_limit", _fake_limit), \
     patch("app.services.taxi_access.taxi.find_user_by_phone", lambda p: None), \
     patch("app.services.taxi_access.taxi.create_user", _fake_create_user):
    connect_taxi_endpoint(r6.id, TaxiConnectIn(phone="+79110343481"), db, traveler)
db.refresh(r6)
check("командируемый подключает сам, отказ при создании не мешает",
      r6.taxi_wanted is True and r6.taxi_status == "подключено",
      f"{r6.taxi_wanted} / {r6.taxi_status}")

r7 = _make(taxi=False)
r7.date_end = date.today() - timedelta(days=1); db.commit()
check("после окончания командировки подключать нечего",
      _fails(lambda: connect_taxi_endpoint(r7.id, None, db, traveler), 422))
db.query(User).filter(User.email == "tmp.antipov@medfarmu.ru").delete(synchronize_session=False)
db.commit()

settings.TAXI_ENABLED = False
```

- [ ] **Шаг 2: убедиться, что тест падает**

Ожидается: `ModuleNotFoundError: No module named 'app.services.taxi_access'`.

- [ ] **Шаг 3: поля заявки**

В `backend/app/models/models.py`, в класс `Request`, после `fact_over_limit_comment` добавить:

```python
    # --- Корпоративное такси ---
    taxi_wanted: Mapped[bool] = mapped_column(Boolean, default=False)      # сотрудник попросил
    taxi_user_id: Mapped[str | None] = mapped_column(String(64))           # он же в кабинете Яндекса
    taxi_limit_id: Mapped[str | None] = mapped_column(String(64))
    taxi_status: Mapped[str] = mapped_column(String(30), default="не требуется")
    taxi_error: Mapped[str | None] = mapped_column(Text)                   # причина, понятная человеку
    taxi_orders: Mapped[list | None] = mapped_column(JSON)                 # снимок поездок
```

В `backend/app/main.py`, в список колонок мини-миграции заявок, добавить:

```python
        "taxi_wanted BOOLEAN DEFAULT 0", "taxi_user_id VARCHAR(64)",
        "taxi_limit_id VARCHAR(64)", "taxi_status VARCHAR(30) DEFAULT 'не требуется'",
        "taxi_error TEXT", "taxi_orders JSON",
```

В `backend/app/schemas/schemas.py`: в `RequestCreateIn` добавить `taxi_wanted: bool = False`,
в `RequestOut` — `taxi_wanted: bool = False`, `taxi_status: str = "не требуется"`,
`taxi_error: str | None = None`, `taxi_orders: list | None = None`.

- [ ] **Шаг 4: правила подключения**

Создать `backend/app/services/taxi_access.py`:

```python
"""Корпоративное такси: открыть сотруднику оплату на срок командировки.

Портал не заказывает машину — он только выдаёт доступ. Срок доступа равен датам поездки,
поэтому закрывать его вручную не нужно и забыть закрыть невозможно.
"""
import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from app.integrations import taxi_yandex as taxi
from app.models.models import Employee, Request
from app.services.audit import log_action
from app.services.limits import taxi_classes_for

log = logging.getLogger("portal.taxi")

STATUS_NONE = "не требуется"
STATUS_OK = "подключено"
STATUS_ERROR = "ошибка"

# Запас в сутки с каждой стороны: выезд бывает ранним утром, возвращение — поздним вечером,
# и человек не должен остаться без оплаченной машины из-за границы суток.
MARGIN = timedelta(days=1)


def connect_taxi(db: Session, req: Request, actor=None) -> dict:
    """Открывает доступ к корпоративному такси по заявке. Ошибку НЕ выбрасывает наружу:
    сбой у Яндекса не должен отменять уже согласованную командировку."""
    if not req.taxi_wanted:
        req.taxi_status = STATUS_NONE
        return {"status": STATUS_NONE}
    if req.taxi_status == STATUS_OK and req.taxi_limit_id:
        # Второй лимит на того же человека — гарантированная путаница: какой из них
        # действует, пришлось бы выяснять человеку.
        return {"status": STATUS_OK, "already": True}

    phone = taxi.normalize_phone(req.employee_phone)
    if not phone:
        req.taxi_status, req.taxi_error = STATUS_ERROR, (
            "Не указан телефон сотрудника — без него корпоративное такси не подключить.")
        return {"status": STATUS_ERROR, "error": req.taxi_error}

    employee = db.get(Employee, req.employee_id) if req.employee_id else None
    category = employee.category if employee else Employee.CAT_STAFF
    classes = taxi_classes_for(db, category)

    try:
        limit_id = taxi.create_limit(
            title=f"Командировка №{req.id}: {req.destination_city}",
            classes=classes,
            start=req.date_start - MARGIN, end=req.date_end + MARGIN)
        user_id = taxi.find_user_by_phone(phone)
        if user_id:
            taxi.attach_limit(user_id, limit_id)
        else:
            user_id = taxi.create_user(req.employee_name, phone, req.employee_email, limit_id)
    except taxi.TaxiError as exc:
        log.warning("Такси по заявке %s не подключено: %s", req.id, exc)
        req.taxi_status, req.taxi_error = STATUS_ERROR, str(exc)
        log_action(db, "Такси не подключено", str(exc), req.id, actor)
        return {"status": STATUS_ERROR, "error": str(exc)}

    req.taxi_user_id, req.taxi_limit_id = user_id, limit_id
    req.taxi_status, req.taxi_error = STATUS_OK, None
    shown = ", ".join(taxi.TAXI_CLASSES.get(c, c) for c in classes) or "без ограничения"
    log_action(db, "Такси подключено",
               f"{shown}; с {(req.date_start - MARGIN).strftime('%d.%m.%Y')} "
               f"по {(req.date_end + MARGIN).strftime('%d.%m.%Y')}", req.id, actor)
    return {"status": STATUS_OK, "classes": classes}
```

- [ ] **Шаг 5: встроить в оформление заявки**

В `backend/app/services/booking_finalize.py`, в самый конец `finalize_from_booking`,
**после** всего остального и **перед** возвратом результата:

```python
    # Корпоративное такси — ПОСЛЕДНИМ шагом: если Яндекс недоступен, заявка всё равно
    # оформлена, «Титул» собран и документ в 1С создан. Ошибка видна в карточке.
    from app.services.taxi_access import connect_taxi
    connect_taxi(db, req, actor)
```

- [ ] **Шаг 6: ручное подключение**

В `backend/app/api/requests.py` добавить эндпоинт (рядом с `fact-comment`):

```python
@router.post("/{request_id}/taxi/connect", response_model=RequestDetailOut)
def connect_taxi_endpoint(request_id: int, data: TaxiConnectIn | None = None,
                          db: Session = Depends(get_db),
                          user: User = Depends(get_current_user)):
    """Подключить корпоративное такси вручную — если сотрудник отказался при создании
    заявки, а потом передумал."""
    from app.services.employees import normalize_name
    from app.services.taxi_access import connect_taxi
    from datetime import date as _date

    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")

    # Право: сам командируемый или администратор. Остальным — нет: доступ к корпоративной
    # оплате открывается на конкретного человека, и решать за него не должен никто.
    is_traveler = normalize_name(req.employee_name) == normalize_name(user.full_name)
    if not (is_traveler or user.role == Role.ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Подключить такси может сам командируемый или администратор портала.")
    if req.date_end < _date.today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Командировка уже закончилась — подключать такси не к чему.")

    if data and data.phone:
        req.employee_phone = data.phone
    req.taxi_wanted = True          # «подключить» и означает «теперь мне такси нужно»
    result = connect_taxi(db, req, user)
    db.commit(); db.refresh(req)
    if result.get("status") == "ошибка":
        # Заявку не рушим — отдаём карточку, в ней видна причина и кнопка «Повторить».
        log.info("Ручное подключение такси по заявке %s не удалось", req.id)
    return _request_detail(db, user, req)
```

В `backend/app/schemas/schemas.py` добавить:

```python
class TaxiConnectIn(BaseModel):
    """Ручное подключение корпоративного такси; телефон можно уточнить прямо здесь."""
    phone: str | None = None
```

и дописать `TaxiConnectIn` в список импортируемых схем в `backend/app/api/requests.py`.

- [ ] **Шаг 7: тесты**

```powershell
& '.\.venv\Scripts\python.exe' test_taxi.py
& '.\.venv\Scripts\python.exe' test_finalize.py
& '.\.venv\Scripts\python.exe' test_autoapprove.py
```

Ожидается: у всех `FAIL: 0`.

- [ ] **Шаг 8: коммит**

```bash
git add backend/app/services/taxi_access.py backend/app/models/models.py backend/app/main.py backend/app/services/booking_finalize.py backend/app/api/requests.py backend/app/schemas/schemas.py backend/test_taxi.py
git commit -m "feat(такси): доступ открывается на срок командировки, сбой Яндекса заявку не отменяет"
```

---

### Task 4: Поездки возвращаются в заявку

**Files:**
- Create: `backend/app/services/taxi_rides.py`
- Modify: `backend/app/main.py` (фоновый опрос)
- Test: `backend/test_taxi.py` (дописать блок 7)

**Interfaces:**
- Consumes: `taxi_yandex.list_rides`, `TaxiRide` (Task 1); поля `taxi_user_id`, `taxi_orders` (Task 3).
- Produces: `taxi_rides.spread_rides(db, rides) -> int`, `taxi_rides.poll_and_store(db) -> int`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_taxi.py`:

```python
print("\n--- 7. Поездки раскладываются по заявкам ---")
import json
from pathlib import Path
from datetime import datetime
from app.integrations.taxi_yandex import parse_rides
from app.services.taxi_rides import spread_rides

rides = parse_rides(json.loads(Path("tests_data/taxi/orders_list.json").read_text(encoding="utf-8")))
target = db.get(Request, created[0])
target.taxi_user_id = "u-100"
target.date_start = datetime.fromisoformat("2026-09-10T07:30:00+03:00").date()
target.date_end = datetime.fromisoformat("2026-09-12T19:10:00+03:00").date()
target.taxi_orders = None
db.commit()

touched = spread_rides(db, rides); db.commit(); db.refresh(target)
check("заявка получила свои поездки", len(target.taxi_orders or []) == 2,
      str(len(target.taxi_orders or [])))
check("чужая поездка (другой сотрудник) не попала",
      all(o["order_id"] != "99887766554433221100aabbccddeeff" for o in target.taxi_orders))
check("у завершённой поездки видна стоимость",
      any(o["cost"] == 540.0 for o in target.taxi_orders), str(target.taxi_orders))
check("незавершённая поездка сохранена без стоимости",
      any(o["cost"] is None for o in target.taxi_orders))
check("затронута одна заявка", touched == 1, str(touched))

# повторная раскладка тех же поездок ничего не меняет
before = json.dumps(target.taxi_orders, ensure_ascii=False, sort_keys=True)
spread_rides(db, rides); db.commit(); db.refresh(target)
check("повтор не задваивает поездки",
      json.dumps(target.taxi_orders, ensure_ascii=False, sort_keys=True) == before)

# уборка тестовых заявок
from app.models.models import Decision, AuditLog, Notification, FileRecord
from pathlib import Path as _P
for rid in created:
    for f in db.query(FileRecord).filter(FileRecord.request_id == rid).all():
        _P(f.path).unlink(missing_ok=True); db.delete(f)
    for m in (Decision, AuditLog, Notification):
        db.query(m).filter(m.request_id == rid).delete()
    r = db.get(Request, rid)
    if r is not None: db.delete(r)
db.commit()
print(f"(тестовые заявки удалены: {created})")
```

- [ ] **Шаг 2: убедиться, что тест падает**

Ожидается: `ModuleNotFoundError: No module named 'app.services.taxi_rides'`.

- [ ] **Шаг 3: раскладка поездок**

Создать `backend/app/services/taxi_rides.py`:

```python
"""Совершённые поездки на такси → в карточку заявки.

Партнёр отдаёт поездки ЗА ПЕРИОД, но не умеет фильтровать по сотруднику, зато у каждой
поездки указан её сотрудник. Поэтому опрос делает ОДИН запрос на всю компанию, а раскладка
по заявкам идёт здесь. Так мы не шлём по запросу на каждую командировку.
"""
import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations import taxi_yandex as taxi
from app.models.models import Request
from app.services.audit import log_action
from app.services.taxi_access import MARGIN

log = logging.getLogger("portal.taxi")


def _as_dict(ride: taxi.TaxiRide) -> dict:
    return {"order_id": ride.order_id, "user_id": ride.user_id,
            "started_at": ride.started_at.isoformat() if ride.started_at else None,
            "finished_at": ride.finished_at.isoformat() if ride.finished_at else None,
            "source": ride.source, "destination": ride.destination,
            "tariff": ride.tariff, "status": ride.status, "cost": ride.cost}


def spread_rides(db: Session, rides: list[taxi.TaxiRide]) -> int:
    """Раскладывает поездки по заявкам. Возвращает число изменённых заявок.

    Поездка попадает в заявку, если совпал сотрудник И дата поездки укладывается в срок
    командировки (с тем же запасом в сутки, что и у выданного доступа). Поездка, не нашедшая
    заявки, пропускается МОЛЧА: у сотрудников бывают и некомандировочные поездки.
    """
    candidates = db.scalars(select(Request).where(Request.taxi_user_id.isnot(None))).all()
    touched = 0
    for req in candidates:
        window_start = req.date_start - MARGIN
        window_end = req.date_end + MARGIN
        mine = []
        for ride in rides:
            if ride.user_id != req.taxi_user_id:
                continue
            when = (ride.started_at or ride.finished_at)
            if when is None or not (window_start <= when.date() <= window_end):
                continue
            mine.append(ride)
        if not mine:
            continue

        was = {o["order_id"]: o for o in (req.taxi_orders or [])}
        now = dict(was)
        added, priced = 0, 0
        for ride in mine:
            fresh = _as_dict(ride)
            old = was.get(ride.order_id)
            if old is None:
                added += 1
            elif old.get("cost") is None and fresh["cost"] is not None:
                priced += 1
            elif old == fresh:
                continue
            now[ride.order_id] = fresh
        if now == was:
            continue

        req.taxi_orders = sorted(now.values(), key=lambda o: o["started_at"] or "")
        touched += 1
        # В журнал пишем ТОЛЬКО изменение — иначе опрос раз в 15 минут забьёт его повторами.
        if added or priced:
            parts = []
            if added:
                parts.append(f"новых поездок: {added}")
            if priced:
                parts.append(f"появилась стоимость у {priced}")
            log_action(db, "Такси: поездки обновлены", "; ".join(parts), req.id, None)
    return touched


def poll_and_store(db: Session) -> int:
    """Один проход опроса: поездки компании за последние сутки → в заявки."""
    till = datetime.now().astimezone()
    since = till - timedelta(days=1)
    rides = taxi.list_rides(since, till)
    if not rides:
        return 0
    touched = spread_rides(db, rides)
    if touched:
        db.commit()
    return touched
```

- [ ] **Шаг 4: фоновый опрос**

В `backend/app/main.py`, рядом с `_start_corteos_poller`, добавить:

```python
# --- Фоновое чтение поездок на такси ---
# Включается только при TAXI_ENABLED=true. Поток-демон: его сбой не роняет портал.
@app.on_event("startup")
def _start_taxi_poller():
    from app.core.config import settings as _s
    if not _s.TAXI_ENABLED:
        return

    def _loop():
        import time
        from app.services.taxi_rides import poll_and_store
        while True:
            time.sleep(_s.TAXI_POLL_SECONDS)
            try:
                with SessionLocal() as _poll_db:
                    poll_and_store(_poll_db)
            except Exception:  # noqa: BLE001 — опрос не должен ронять портал
                log.exception("Опрос поездок на такси не удался")

    threading.Thread(target=_loop, daemon=True, name="taxi-poller").start()
```

- [ ] **Шаг 5: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_taxi.py
```

Ожидается: `FAIL: 0`.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/services/taxi_rides.py backend/app/main.py backend/test_taxi.py
git commit -m "feat(такси): поездки подтягиваются в заявку одним запросом на компанию"
```

---

### Task 5: Экран

**Files:**
- Modify: `frontend/src/pages/RequestNew.tsx` (переключатель и подсказка к телефону)
- Create: `frontend/src/components/TaxiBlock.tsx`
- Modify: `frontend/src/pages/RequestDetail.tsx` (блок «Такси»)
- Modify: `frontend/src/api.ts` (поля в типе заявки)

**Interfaces:**
- Consumes: `POST /api/requests/{id}/taxi/connect` (Task 3), поля `taxi_*` в карточке.

- [ ] **Шаг 1: типы**

В `frontend/src/api.ts`, в интерфейс заявки, добавить:

```ts
  taxi_wanted?: boolean
  taxi_status?: string
  taxi_error?: string | null
  taxi_orders?: {
    order_id: string; started_at: string | null; source: string; destination: string
    tariff: string; status: string; cost: number | null
  }[] | null
```

- [ ] **Шаг 2: переключатель в форме создания**

В `frontend/src/pages/RequestNew.tsx` после поля `employee_phone` (строка 136) добавить:

```tsx
            <Form.Item name="taxi_wanted" valuePropName="checked"
              label="Корпоративное такси"
              tooltip="Портал откроет вам корпоративную оплату в приложении Яндекс Go на даты командировки. Машину вы закажете сами в приложении.">
              <Switch checkedChildren="нужно" unCheckedChildren="не нужно" />
            </Form.Item>
```

и поправить поле телефона — подсказка и обязательность при включённом такси:

```tsx
            <Form.Item noStyle shouldUpdate={(a, b) => a.taxi_wanted !== b.taxi_wanted}>
              {({ getFieldValue }) => (
                <Form.Item name="employee_phone" label="Телефон"
                  extra={getFieldValue('taxi_wanted')
                    ? 'Укажите номер, на котором установлен Яндекс Go — на него подключится корпоративная оплата.'
                    : undefined}
                  rules={getFieldValue('taxi_wanted')
                    ? [{ required: true, message: 'Для корпоративного такси нужен номер телефона' }]
                    : []}>
                  <Input placeholder="+7 900 000-00-00" />
                </Form.Item>
              )}
            </Form.Item>
```

(в импорт из `antd` добавить `Switch`; прежний блок `Form.Item name="employee_phone"` удалить).

- [ ] **Шаг 3: блок в карточке**

Создать `frontend/src/components/TaxiBlock.tsx`:

```tsx
// Блок «Такси» в карточке заявки. Портал не заказывает машину — он только открывает
// сотруднику корпоративную оплату; заказ тот делает в приложении Яндекс Go.
import { useState } from 'react'
import { Alert, App as AntdApp, Button, Card, Input, Modal, Space, Table, Tag, Typography } from 'antd'
import { api, errorText } from '../api'

interface Ride {
  order_id: string
  started_at: string | null
  source: string
  destination: string
  tariff: string
  status: string
  cost: number | null
}

interface Props {
  requestId: number
  status?: string
  error?: string | null
  rides?: Ride[] | null
  canConnect: boolean          // сам командируемый или администратор, и поездка не прошла
  onChanged: () => void
}

const money = (v: number | null) =>
  v === null ? '—' : v.toLocaleString('ru-RU', { minimumFractionDigits: 2 }) + ' ₽'

export default function TaxiBlock({ requestId, status, error, rides, canConnect, onChanged }: Props) {
  const { message } = AntdApp.useApp()
  const [asking, setAsking] = useState(false)
  const [phone, setPhone] = useState('')
  const [busy, setBusy] = useState(false)

  const connect = () => {
    setBusy(true)
    api.post(`/requests/${requestId}/taxi/connect`, phone ? { phone } : {})
      .then(() => { message.success('Запрос отправлен'); setAsking(false); onChanged() })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setBusy(false))
  }

  const total = (rides || []).reduce((sum, r) => sum + (r.cost || 0), 0)

  return (
    <Card title="Такси" size="small">
      <Space direction="vertical" size={10} style={{ width: '100%' }}>
        {status === 'подключено' && (
          <Alert type="success" showIcon message="Корпоративное такси подключено"
            description="Закажите машину в приложении Яндекс Go, выбрав способ оплаты «Корпоративный счёт»." />
        )}
        {status === 'ошибка' && (
          <Alert type="error" showIcon message="Такси подключить не удалось" description={error}
            action={canConnect && <Button size="small" onClick={() => setAsking(true)}>Повторить</Button>} />
        )}
        {status === 'не требуется' && (
          <Space>
            <Typography.Text type="secondary">Корпоративное такси не запрашивалось.</Typography.Text>
            {canConnect && <Button size="small" onClick={() => setAsking(true)}>Подключить такси</Button>}
          </Space>
        )}

        {!!(rides && rides.length) && (
          <>
            <Table<Ride> rowKey="order_id" size="small" pagination={false} dataSource={rides}
              scroll={{ x: 'max-content' }}
              columns={[
                { title: 'Дата', dataIndex: 'started_at', width: 150,
                  render: (v: string | null) => v ? new Date(v).toLocaleString('ru-RU') : '—' },
                { title: 'Откуда', dataIndex: 'source' },
                { title: 'Куда', dataIndex: 'destination' },
                { title: 'Класс', dataIndex: 'tariff', width: 110 },
                { title: 'Стоимость', dataIndex: 'cost', width: 130,
                  render: (v: number | null) => v === null
                    ? <Tag>в пути</Tag>
                    : money(v) },
              ]} />
            <Typography.Text strong>Итого по завершённым поездкам: {money(total)}</Typography.Text>
          </>
        )}
      </Space>

      <Modal open={asking} title="Подключить корпоративное такси" okText="Подключить"
        cancelText="Отмена" confirmLoading={busy} onOk={connect} onCancel={() => setAsking(false)}>
        <Space direction="vertical" style={{ width: '100%' }}>
          <Typography.Text>
            Укажите номер телефона, на котором установлен Яндекс Go — на него подключится
            корпоративная оплата на даты командировки.
          </Typography.Text>
          <Input placeholder="+7 900 000-00-00" value={phone}
            onChange={(e) => setPhone(e.target.value)} />
        </Space>
      </Modal>
    </Card>
  )
}
```

- [ ] **Шаг 4: вставить блок в карточку**

В `frontend/src/pages/RequestDetail.tsx` после блока `<Card title="Документы">` (строка 511)
добавить:

```tsx
          <TaxiBlock requestId={req.id} status={req.taxi_status} error={req.taxi_error}
            rides={req.taxi_orders} onChanged={load}
            canConnect={
              (req.employee_name === me?.full_name || me?.role === 'admin')
              && new Date(req.date_end) >= new Date(new Date().toDateString())} />
```

Имена взяты из самого файла: вошедший — `me` (строка 72), перезагрузка карточки — `load`
(строка 107). Добавить импорт `import TaxiBlock from '../components/TaxiBlock'`.
Сравнение ФИО здесь грубое (строка в строку) намеренно: это лишь показ кнопки, настоящее
право проверяет сервер через `normalize_name`.

- [ ] **Шаг 5: сборка и проверка глазами**

```powershell
Set-Location C:\TravelmartIntegration\frontend; npm run build
```

Поднять сервер на свободном порту (`.venv\Scripts\python.exe -m uvicorn app.main:app --port 8125`),
войти сотрудником и проверить: переключатель в форме, обязательность телефона при
включённом такси, блок «Такси» в карточке со строкой «не запрашивалось» и кнопкой.
Создание заявки при `TAXI_ENABLED=false` не должно ничего ломать. Тестовые заявки удалить.

- [ ] **Шаг 6: коммит**

```bash
git add frontend/src/api.ts frontend/src/pages/RequestNew.tsx frontend/src/pages/RequestDetail.tsx frontend/src/components/TaxiBlock.tsx
git commit -m "feat(интерфейс): сотрудник сам выбирает такси, в карточке — доступ и поездки"
```

---

### Task 6: Документация и полный прогон

**Files:**
- Modify: `CLAUDE.md`, `docs/КОНТЕКСТ — передача агенту.md`,
  `docs/Карта функционала (рабочий список).md`, `docs/Путь сотрудника (что реально, что заглушка).md`

- [ ] **Шаг 1: полный прогон**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
$bad=0
foreach ($t in 'test_ad_login','test_autoapprove','test_backup','test_booking_fact','test_corteos','test_finalize','test_handoff','test_limits_edit','test_module3','test_module5','test_module15','test_taxi','test_ticketing','test_v40','test_validation','test_visibility') {
  & '.\.venv\Scripts\python.exe' "$t.py" > $null 2>&1
  if ($LASTEXITCODE -ne 0) { $bad++; Write-Host "КРАСНЫЙ: $t" }
}
Write-Host "Красных тестов: $bad из 16"
```

Ожидается: `Красных тестов: 0 из 16`. Прогнать **дважды подряд** — так ловятся тесты,
мешающие друг другу через переиспользованные номера заявок.

- [ ] **Шаг 2: снять отмену такси в CLAUDE.md**

Найти блок «### ❌ Корпоративное такси — ПОЛНОСТЬЮ ОТМЕНЕНО (решение пользователя 2026-07-16)»
и заменить заголовок и первый абзац на:

```markdown
### ✅ Корпоративное такси — ВОЗВРАЩЕНО в проект (решение владельца 2026-08-03)
⚠️ Отмена от 16.07.2026 («полностью исключаем, считай что его не было») — решение ПРЕЖНЕГО
владельца, до передачи проекта. Нынешний владелец 03.08.2026 решил иначе. Ниже — как сделано.

Портал **не заказывает машину**: он открывает сотруднику корпоративную оплату в приложении
Яндекс Go ровно на даты командировки, а заказ тот делает сам в приложении — с картой
и подсказками адресов. Поэтому не понадобились ни экран выбора точек, ни геокодер.
- Класс машины ограничивает Яндекс по лимиту, который создаёт портал; разрешённые классы
  задаются в «Справочник → Лимиты» (колонка «Класс такси») и правятся владельцем сами.
- Доступ выдаётся на даты поездки с запасом в сутки и **закрывается сам** — забыть его
  выключить невозможно.
- Сотрудник сам решает, нужно ли ему такси; отказался при создании — подключает кнопкой
  в карточке (он сам или администратор), пока командировка не закончилась.
- Поездки возвращаются в карточку со стоимостью: их список читается ОДНИМ запросом на всю
  компанию (партнёр умеет фильтр по датам, но не по сотруднику) и раскладывается по заявкам.
- Файлы: `integrations/taxi_yandex.py` (протокол), `services/taxi_access.py` (подключение),
  `services/taxi_rides.py` (поездки), `check_taxi.py` (проверка связи), тест `test_taxi.py`.
- ⏳ Ждёт ключа: `TAXI_ENABLED=false`, `TAXI_TOKEN` пуст. Вживую НЕ проверено ничего.
  ⚠️ Документацией НЕ подтверждено, что заведённый через API сотрудник сразу видит
  корпоративную оплату в приложении — проверить на одном человеке в первый же день.
```

- [ ] **Шаг 3: контекст передачи**

В `docs/КОНТЕКСТ — передача агенту.md`:
- в «Как запускать» изменить «Всего **пятнадцать**» на «Всего **шестнадцать**» и дописать
  `test_taxi` в список;
- в таблицу «Состояние: заглушки и чего ждут» добавить строку:
  `| Корпоративное такси (`TAXI_ENABLED=false`) | ключ кабинета Яндекс Такси от владельца |`

- [ ] **Шаг 4: карта функционала и путь сотрудника**

В `docs/Карта функционала (рабочий список).md` добавить новый пункт после модуля 8:

```markdown
### 8а. Корпоративное такси — 🟡 код готов, ждёт ключа (2026-08-03)
- Есть: портал открывает сотруднику корпоративную оплату Яндекс Go на даты командировки
  (лимит с разрешёнными классами машин), сотрудник заказывает в приложении; поездки
  возвращаются в карточку со стоимостью. Класс машины правится в «Справочник → Лимиты».
- Портал НЕ заказывает машину и не тратит деньги сам — только выдаёт доступ.
- Надо: ключ кабинета (`TAXI_TOKEN`), затем `TAXI_ENABLED=true`. Вживую не проверено.
- Тест `test_taxi.py`, проверка связи `check_taxi.py`.
```

В `docs/Путь сотрудника (что реально, что заглушка).md` в конец описания создания заявки
дописать: «При создании сотрудник может попросить корпоративное такси, указав телефон;
доступ открывается после согласования, на даты поездки, и закрывается сам».

- [ ] **Шаг 5: коммит**

```bash
git add CLAUDE.md "docs/КОНТЕКСТ — передача агенту.md" "docs/Карта функционала (рабочий список).md" "docs/Путь сотрудника (что реально, что заглушка).md"
git commit -m "docs: корпоративное такси возвращено в проект и описано"
```

- [ ] **Шаг 6: сказать владельцу, что от него нужно**

Простыми словами: (1) прислать ключ кабинета Яндекс Такси → впишу в `.env`;
(2) запустить `check_taxi.py` — покажет, отвечает ли кабинет и кто из сотрудников там уже есть;
(3) подключить **одного** человека на короткие даты и проверить, появилась ли у него в
приложении Яндекс Go оплата «Корпоративный счёт»; (4) только потом `TAXI_ENABLED=true`;
(5) перезапустить портал; (6) отправить ветку на GitHub.
