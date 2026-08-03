# Юридическое лицо в заявке и два ключа такси — план работ

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** заявка выбирает юр. лицо (МФД / МФО / GreenEmpire), корпоративное такси берёт ключ кабинета по этому выбору, а для GreenEmpire такси недоступно и портал говорит об этом внятно.

**Architecture:** выбор ключа живёт одной функцией `token_for(org)` в `integrations/taxi_yandex.py` — там же, где протокол; все обращения к Яндексу получают юр. лицо параметром. Правило «нет кабинета — нет такси» вытекает из той же функции и проверяется на сервере в трёх местах (создание заявки, кнопка подключения, само подключение). Поездки опрашиваются по каждому кабинету отдельно и раскладываются с учётом кабинета, в котором заведён сотрудник.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, SQLite; React 19 + TypeScript + Ant Design 6.

**Спека:** `docs/superpowers/specs/2026-08-03-legal-entity-and-taxi-keys-design.md`.

## Global Constraints

- Комментарии в коде и тексты интерфейса — **на русском**.
- Тесты — **отдельные скрипты со счётчиком OK/FAIL, не pytest**; дополняется `backend/test_taxi.py`.
- Запуск тестов (обязателен `PYTHONIOENCODING=utf-8`):
  ```powershell
  Set-Location C:\TravelmartIntegration\backend
  $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
  & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_taxi.py
  ```
- **Прогонять тесты подряд, а не только по одному** — SQLite выдаёт номера удалённых заявок заново.
- Ключи Яндекса — **только в `.env`**, никогда в коде, тестах и git; в текстах ошибок и в журнале ключа быть не должно.
- Значения юр. лиц: **МФД, МФО, GreenEmpire**. Старое `ИП Бордей` принимается на входе, но в списке не показывается.
- Кабинеты есть только у **МФД и МФО**; GreenEmpire, пустое значение и любое незнакомое — такси недоступно.
- Правка интерфейса не видна, пока не выполнен `cd frontend; npm run build`.
- Ветка работы: `feature/taxi-legal-entity` от текущей `feature/ad-sso`.
- Коммит на задачу, тексты коммитов на русском.

---

### Task 0: Ветка и базовый прогон

- [ ] **Шаг 1: создать ветку**

```bash
cd /c/TravelmartIntegration
git checkout -b feature/taxi-legal-entity
```

- [ ] **Шаг 2: убедиться, что затрагиваемые тесты зелёные ДО начала**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
foreach ($t in 'test_taxi','test_module3','test_v40','test_finalize','test_autoapprove') {
  Write-Host "== $t"; & '.\.venv\Scripts\python.exe' "$t.py" | Select-Object -Last 2
}
```

Ожидается: у всех `FAIL: 0`. (`test_admin_panel` красный по чужой причине — «в базе два администратора»; к этой работе отношения не имеет.)

---

### Task 1: Ключ по юр. лицу

**Files:**
- Modify: `backend/app/core/config.py` (блок такси)
- Modify: `backend/.env.example`
- Modify: `backend/app/integrations/taxi_yandex.py`
- Modify: `backend/check_taxi.py`
- Test: `backend/test_taxi.py` (дописать блок 8)

**Interfaces:**
- Produces: `taxi_yandex.TAXI_ORGS: tuple[str, ...]`, `taxi_yandex.token_for(org) -> tuple[str, str] | None`, новые подписи `find_user_by_phone(phone, org)`, `create_limit(title, classes, start, end, org)`, `create_user(fullname, phone, email, limit_id, org)`, `attach_limit(user_id, limit_id, org)`, `list_rides(since, till, org)`, `list_users(org)`.
- Настройки: `TAXI_TOKEN_MFD`, `TAXI_TOKEN_MFO`, `TAXI_CLIENT_ID_MFD`, `TAXI_CLIENT_ID_MFO` (старые `TAXI_TOKEN`, `TAXI_CLIENT_ID` удалены).

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_taxi.py` перед строкой `print(f"\nИТОГО...")` (она в самом конце файла):

```python
print("\n--- 8. Ключ выбирается по юридическому лицу ---")
from app.integrations.taxi_yandex import TAXI_ORGS, token_for

settings.TAXI_TOKEN_MFD = "ключ-мфд"
settings.TAXI_TOKEN_MFO = "ключ-мфо"
settings.TAXI_CLIENT_ID_MFD = "каб-мфд"
settings.TAXI_CLIENT_ID_MFO = ""

check("кабинеты есть только у МФД и МФО", set(TAXI_ORGS) == {"МФД", "МФО"}, str(TAXI_ORGS))
check("у МФД свой ключ", token_for("МФД") == ("ключ-мфд", "каб-мфд"), str(token_for("МФД")))
check("у МФО свой ключ", token_for("МФО") == ("ключ-мфо", ""), str(token_for("МФО")))
check("у GreenEmpire кабинета нет", token_for("GreenEmpire") is None)
check("пустое юр. лицо — кабинета нет", token_for(None) is None and token_for("") is None)
check("незнакомое юр. лицо — кабинета нет", token_for("ООО Ромашка") is None)

settings.TAXI_TOKEN_MFO = ""
check("кабинет без заполненного ключа считается неподключённым", token_for("МФО") is None)
settings.TAXI_TOKEN_MFO = "ключ-мфо"
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
& '.\.venv\Scripts\python.exe' test_taxi.py
```

Ожидается: `ImportError: cannot import name 'TAXI_ORGS' from 'app.integrations.taxi_yandex'`.

- [ ] **Шаг 3: настройки**

В `backend/app/core/config.py` заменить блок такси на:

```python
    # --- Корпоративное такси (Яндекс Такси Бизнес) ---
    # Портал НЕ заказывает машину: он открывает сотруднику корпоративную оплату на срок
    # командировки, заказ тот делает в приложении Яндекс Go.
    # Ключ СВОЙ у каждого юр. лица: такси оплачивается с кабинета того, чьи это деньги.
    # У GreenEmpire (бывш. «ИП Бордей») кабинета нет — такси ему недоступно.
    TAXI_ENABLED: bool = False
    TAXI_TOKEN_MFD: str = ""             # OAuth-токен кабинета МФД — только в .env
    TAXI_TOKEN_MFO: str = ""             # OAuth-токен кабинета МФО — только в .env
    TAXI_CLIENT_ID_MFD: str = ""         # если у токена несколько кабинетов; пусто = не слать
    TAXI_CLIENT_ID_MFO: str = ""
    TAXI_BASE_URL: str = "https://b2b-api.go.yandex.ru/integration/2.0"
    TAXI_TIMEOUT: int = 30
    TAXI_POLL_SECONDS: int = 900         # как часто читать поездки (они не горят)
```

В `backend/.env.example` заменить строки такси на:

```
# Корпоративное такси (Яндекс Такси Бизнес). Пока ключей нет — оставить false.
# Ключ свой у каждого юр. лица; у GreenEmpire кабинета нет.
TAXI_ENABLED=false
TAXI_TOKEN_MFD=
TAXI_TOKEN_MFO=
TAXI_CLIENT_ID_MFD=
TAXI_CLIENT_ID_MFO=
```

- [ ] **Шаг 4: выбор ключа и юр. лицо в каждом вызове**

В `backend/app/integrations/taxi_yandex.py` после словаря `TAXI_CLASSES` добавить:

```python
# Юр. лица, у которых есть кабинет корпоративного такси. Всё остальное (GreenEmpire,
# пустое значение, незнакомая строка) — такси недоступно.
TAXI_ORGS = ("МФД", "МФО")

_TOKEN_SETTINGS = {
    "МФД": ("TAXI_TOKEN_MFD", "TAXI_CLIENT_ID_MFD"),
    "МФО": ("TAXI_TOKEN_MFO", "TAXI_CLIENT_ID_MFO"),
}


def token_for(org: str | None) -> tuple[str, str] | None:
    """Ключ и идентификатор кабинета для юр. лица; None — такси ему недоступно.

    Одна функция на весь портал: и правило «у кого есть кабинет», и выбор ключа. Иначе
    список юр. лиц с такси разъедется по коду, и однажды заказ уйдёт не в тот кабинет.
    Незаполненный ключ = кабинет ещё не подключили — это не ошибка, а «пока нельзя».
    """
    names = _TOKEN_SETTINGS.get((org or "").strip())
    if names is None:
        return None
    token = getattr(settings, names[0], "") or ""
    if not token:
        return None
    return token, (getattr(settings, names[1], "") or "")
```

Переписать `_call`, чтобы ключ брался по юр. лицу:

```python
def _call(method: str, path: str, org: str | None, *, body: dict | None = None,
          params: str = "", idempotency: bool = False) -> dict:
    """Запрос к кабинету нужного юр. лица. В отличие от Демлинка ошибку НЕ глотаем:
    причину должен увидеть человек в карточке заявки."""
    if not settings.TAXI_ENABLED:
        raise TaxiError("Корпоративное такси выключено в настройках портала.")
    keys = token_for(org)
    if keys is None:
        raise TaxiError(f"У юр. лица «{org or 'не выбрано'}» нет кабинета корпоративного такси.")
    token, client_id = keys

    url = f"{settings.TAXI_BASE_URL}{path}{params}"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    if client_id:
        headers["X-YaTaxi-Selected-Corp-Client-Id"] = client_id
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
    except TaxiError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise TaxiError(f"Не удалось связаться с Яндекс Такси: {exc}") from exc
```

Дальше во всех обращениях добавить юр. лицо. Заменить пять функций целиком:

```python
def find_user_by_phone(phone: str, org: str) -> str | None:
    """Идентификатор сотрудника в кабинете юр. лица; None — если его там нет."""
    if not settings.TAXI_ENABLED:
        return None
    try:
        answer = _call("POST", "/users/by_phone", org, body={"phone": phone})
    except TaxiError:
        return None      # нет так нет: вызывающий заведёт сотрудника
    return answer.get("id")


def list_users(org: str) -> list[dict]:
    """Весь список сотрудников кабинета (постранично). Нужен служебному check_taxi.py."""
    if not settings.TAXI_ENABLED:
        return []
    users, cursor = [], None
    while True:
        params = f"?limit=100{'&cursor=' + cursor if cursor else ''}"
        answer = _call("GET", "/users", org, params=params)
        users.extend(answer.get("items") or [])
        cursor = answer.get("cursor")
        if not cursor:
            return users


def create_limit(title: str, classes: list[str], start: date, end: date, org: str) -> str:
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
    answer = _call("POST", "/limit", org, body=body, idempotency=True)
    limit_id = answer.get("id")
    if not limit_id:
        raise TaxiError("Яндекс Такси не вернул идентификатор лимита.")
    return limit_id


def create_user(fullname: str, phone: str, email: str | None, limit_id: str, org: str) -> str:
    """Завести сотрудника в кабинете. Телефон занят → отдаём существующего."""
    body = {"fullname": fullname, "phone": phone, "is_active": True,
            "limits": [{"limit_id": limit_id, "service": "taxi"}]}
    if email:
        body["email"] = email
    try:
        answer = _call("POST", "/users", org, body=body, idempotency=True)
    except TaxiConflict as exc:
        if exc.existing_user_id:
            return exc.existing_user_id
        raise
    user_id = answer.get("id")
    if not user_id:
        raise TaxiError("Яндекс Такси не вернул идентификатор сотрудника.")
    return user_id


def attach_limit(user_id: str, limit_id: str, org: str) -> None:
    """Привязать лимит к уже существующему сотруднику."""
    _call("PATCH", "/users", org, params=f"?user_id={user_id}",
          body={"is_active": True, "limits": [{"limit_id": limit_id, "service": "taxi"}]})


def list_rides(since: datetime | None, till: datetime | None, org: str) -> list[TaxiRide]:
    """Поездки кабинета юр. лица за период. Партнёр не умеет фильтровать по сотруднику —
    раскладываем по заявкам на своей стороне (см. services/taxi_rides.py)."""
    if not settings.TAXI_ENABLED or token_for(org) is None:
        return []
    params = "?limit=100"
    if since:
        params += f"&since_datetime={since.isoformat()}"
    if till:
        params += f"&till_datetime={till.isoformat()}"
    return parse_rides(_call("GET", "/orders/list", org, params=params))
```

- [ ] **Шаг 5: проверка связи по обоим кабинетам**

Полностью заменить `backend/check_taxi.py` на:

```python
# -*- coding: utf-8 -*-
"""Проверка связи с кабинетами Яндекс Такси. НИЧЕГО не меняет и не заказывает.

Запуск из папки backend:  .venv\\Scripts\\python.exe check_taxi.py
"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from app.core.config import settings
from app.integrations import taxi_yandex
from app.models.db import SessionLocal
from app.models.models import User

settings.TAXI_ENABLED = True     # для проверки включаем локально, в .env не трогаем

db = SessionLocal()
ours = db.query(User).all()
checked = 0
for org in taxi_yandex.TAXI_ORGS:
    if taxi_yandex.token_for(org) is None:
        print(f"[{org}] ключ не задан — кабинет пропущен.")
        continue
    checked += 1
    try:
        users = taxi_yandex.list_users(org)
    except taxi_yandex.TaxiError as exc:
        print(f"[{org}] кабинет не ответил: {exc}")
        continue
    by_email = {(u.get("email") or "").lower(): u for u in users if u.get("email")}
    found = [u for u in ours if u.email.lower() in by_email]
    print(f"[{org}] отвечает. Сотрудников в кабинете: {len(users)}; "
          f"наших учётных записей там: {len(found)} из {len(ours)}")
    for u in found[:10]:
        print("     ", u.full_name, "|", u.email)

if not checked:
    print("Ни один ключ не задан (TAXI_TOKEN_MFD / TAXI_TOKEN_MFO в backend/.env).")
    sys.exit(1)
```

- [ ] **Шаг 6: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_taxi.py
```

Ожидается: падение в блоках 6–7 с `TypeError: create_limit() missing 1 required positional argument: 'org'` — это нормально, их чиним в Task 2. Блок 8 при этом должен быть зелёным. Если падает блок 8 — разбираться здесь.

- [ ] **Шаг 7: коммит**

```bash
git add backend/app/core/config.py backend/.env.example backend/app/integrations/taxi_yandex.py backend/check_taxi.py backend/test_taxi.py
git commit -m "feat(такси): свой ключ у каждого юр. лица, GreenEmpire без кабинета"
```

---

### Task 2: Подключение с учётом юр. лица

**Files:**
- Modify: `backend/app/models/models.py` (поле `taxi_org`), `backend/app/main.py` (мини-миграция)
- Modify: `backend/app/services/taxi_access.py`
- Modify: `backend/app/api/requests.py` (`_request_out`, эндпоинт подключения)
- Modify: `backend/app/schemas/schemas.py` (`RequestOut`)
- Test: `backend/test_taxi.py` (поправить блоки 6–6б, дописать 6в)

**Interfaces:**
- Consumes: `taxi_yandex.token_for`, новые подписи вызовов (Task 1).
- Produces: поле заявки `taxi_org: str | None`; `taxi_access.connect_taxi(db, req, actor) -> dict` (подпись прежняя, поведение расширено).

- [ ] **Шаг 1: поправить существующие проверки под новые подписи**

В `backend/test_taxi.py`, в блоке 6, заменить подставные функции — у них появился аргумент юр. лица:

```python
settings.TAXI_ENABLED = True
settings.TAXI_TOKEN_MFD = "ключ-мфд"
settings.TAXI_TOKEN_MFO = "ключ-мфо"
calls = {}
def _fake_limit(title, classes, start, end, org):
    calls["classes"], calls["start"], calls["end"], calls["org"] = classes, start, end, org
    return "lim-1"
def _fake_create_user(fullname, phone, email, limit_id, org):
    calls["phone"], calls["limit"], calls["user_org"] = phone, limit_id, org
    return "u-100"
```

и все подстановки `find_user_by_phone` заменить с `lambda p: None` на `lambda p, o: None`
(таких мест три: в блоке 6, в блоке 6б и в проверке занятого телефона).

В подставном `_fake_call` (проверка занятого телефона) добавить аргумент юр. лица:

```python
def _fake_call(method, path, org, *, body=None, params="", idempotency=False):
```

- [ ] **Шаг 2: дописать новые проверки**

Дописать в `backend/test_taxi.py` сразу после блока 6б:

```python
print("\n--- 6в. Юр. лицо и доступность такси ---")

# Кабинет запоминается в заявке — иначе поездки не разложить по кабинетам
with patch("app.services.taxi_access.taxi.create_limit", _fake_limit), \
     patch("app.services.taxi_access.taxi.find_user_by_phone", lambda p, o: None), \
     patch("app.services.taxi_access.taxi.create_user", _fake_create_user):
    r8 = _make()
    connect_taxi(db, r8, hr); db.commit()
check("ключ взят по юр. лицу заявки", calls.get("org") == "МФД", str(calls.get("org")))
check("кабинет запомнен в заявке", r8.taxi_org == "МФД", str(r8.taxi_org))

# GreenEmpire: такси недоступно
r9 = _make(payer="GreenEmpire")
connect_taxi(db, r9, hr); db.commit()
check("GreenEmpire → такси не подключается",
      r9.taxi_status == "ошибка" and "GreenEmpire" in (r9.taxi_error or ""),
      f"{r9.taxi_status} / {r9.taxi_error}")
check("GreenEmpire → кабинет не запомнен", r9.taxi_org is None, str(r9.taxi_org))

# Пустое юр. лицо
r10 = _make(payer=None)
connect_taxi(db, r10, hr); db.commit()
check("без юр. лица такси не подключается",
      r10.taxi_status == "ошибка" and "юридическое лицо" in (r10.taxi_error or "").lower(),
      f"{r10.taxi_status} / {r10.taxi_error}")

# Создание заявки: GreenEmpire + такси = отказ; GreenEmpire без такси — обычная заявка
check("заявка GreenEmpire с такси не создаётся",
      _fails(lambda: _make(payer="GreenEmpire", taxi=True, keep=False), 422))
r11 = _make(payer="GreenEmpire", taxi=False)
check("заявка GreenEmpire без такси создаётся", r11.id is not None)

# Кнопка «Подключить» по заявке GreenEmpire — отказ
check("кнопка «Подключить» по GreenEmpire отказывает",
      _fails(lambda: connect_taxi_endpoint(r11.id, TaxiConnectIn(phone="+79110343481"),
                                           db, traveler), 422))

# Старое значение «ИП Бордей» по-прежнему принимается
r12 = _make(payer="ИП Бордей", taxi=False)
check("старое «ИП Бордей» в заявке принимается", r12.payer == "ИП Бордей", str(r12.payer))
```

Функцию `_make` в блоке 6 заменить на версию с юр. лицом и возможностью не запоминать
номер (для проверок, где создание должно упасть):

```python
def _make(taxi=True, phone="8 (911) 034-34-81", who="Антипов Степан Александрович",
          payer="МФД", keep=True):
    fields = dict(employee_name=who, employee_phone=phone, payer=payer,
                  destination_city="Казань", date_start=d1, date_end=d2,
                  purpose="Решение рабочих вопросов", trip_composition="билеты и отель",
                  transport_type="ж/д", transport_class="купе",
                  transport_cost=6000, accommodation_cost=5000, taxi_wanted=taxi)
    out = create_request(RequestCreateIn(**fields), db, hr)
    if keep:
        created.append(out["id"])
    return db.get(Request, out["id"])
```

- [ ] **Шаг 3: убедиться, что тест падает**

```powershell
& '.\.venv\Scripts\python.exe' test_taxi.py
```

Ожидается: `[FAIL] кабинет запомнен в заявке None` и отказ не срабатывает на GreenEmpire.

- [ ] **Шаг 4: поле «кабинет» в заявке**

В `backend/app/models/models.py`, в блок такси класса `Request`, после `taxi_user_id` добавить:

```python
    taxi_org: Mapped[str | None] = mapped_column(String(20))                # кабинет: МФД / МФО
```

В `backend/app/main.py`, в список колонок мини-миграции заявок, добавить:

```python
        "taxi_org VARCHAR(20)",
```

В `backend/app/schemas/schemas.py`, в `RequestOut`, рядом с полями такси добавить:

```python
    taxi_org: str | None = None
```

В `backend/app/api/requests.py`, в `_request_out`, в строку с полями такси добавить
`"taxi_org": req.taxi_org,`.

- [ ] **Шаг 5: правила подключения**

В `backend/app/services/taxi_access.py` заменить тело `connect_taxi` (часть после проверки
повторного подключения) на:

```python
    # Юр. лицо решает, из какого кабинета открывать оплату. Нет кабинета — нет такси.
    # Проверяем ЗДЕСЬ, а не только при создании заявки: юр. лицо могли поменять после
    # согласования, и тогда мы обратились бы не в тот кабинет.
    org = (req.payer or "").strip()
    if taxi.token_for(org) is None:
        req.taxi_status, req.taxi_error = STATUS_ERROR, (
            f"У юр. лица «{org}» нет кабинета корпоративного такси." if org
            else "В заявке не выбрано юридическое лицо — неизвестно, из какого кабинета "
                 "открывать корпоративную оплату.")
        return {"status": STATUS_ERROR, "error": req.taxi_error}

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
            start=req.date_start - MARGIN, end=req.date_end + MARGIN, org=org)
        user_id = taxi.find_user_by_phone(phone, org)
        if user_id:
            taxi.attach_limit(user_id, limit_id, org)
        else:
            user_id = taxi.create_user(req.employee_name, phone, req.employee_email,
                                       limit_id, org)
    except taxi.TaxiError as exc:
        log.warning("Такси по заявке %s не подключено: %s", req.id, exc)
        req.taxi_status, req.taxi_error = STATUS_ERROR, str(exc)
        log_action(db, "Такси не подключено", str(exc), req.id, actor)
        return {"status": STATUS_ERROR, "error": str(exc)}

    req.taxi_user_id, req.taxi_limit_id, req.taxi_org = user_id, limit_id, org
    req.taxi_status, req.taxi_error = STATUS_OK, None
    shown = ", ".join(taxi.TAXI_CLASSES.get(c, c) for c in classes) or "без ограничения"
    log_action(db, "Такси подключено",
               f"{org}; {shown}; с {(req.date_start - MARGIN).strftime('%d.%m.%Y')} "
               f"по {(req.date_end + MARGIN).strftime('%d.%m.%Y')}", req.id, actor)
    return {"status": STATUS_OK, "classes": classes, "org": org}
```

- [ ] **Шаг 6: отказ при создании заявки и на кнопке**

В `backend/app/api/requests.py`, в `create_request`, сразу после проверки превышения
лимитов (после блока с `over_limit_comment`) добавить:

```python
    # Такси оплачивается с кабинета юр. лица. Нет кабинета — просьба невыполнима, и сказать
    # об этом надо СРАЗУ, а не после согласования, когда сотрудник уже ждёт машину.
    if data.taxi_wanted:
        from app.integrations.taxi_yandex import token_for
        if token_for(data.payer) is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Для юр. лица «{data.payer}» корпоративное такси не подключено."
                if data.payer else
                "Выберите юридическое лицо — без него корпоративное такси не подключить.")
```

В том же файле, в `connect_taxi_endpoint`, после проверки даты окончания добавить:

```python
    from app.integrations.taxi_yandex import token_for
    if token_for(req.payer) is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Для юр. лица «{req.payer}» корпоративное такси не подключено."
            if req.payer else
            "В заявке не выбрано юридическое лицо — подключить такси не к чему.")
```

- [ ] **Шаг 7: тесты**

```powershell
& '.\.venv\Scripts\python.exe' test_taxi.py
& '.\.venv\Scripts\python.exe' test_finalize.py
& '.\.venv\Scripts\python.exe' test_autoapprove.py
```

Ожидается: у всех `FAIL: 0`.

- [ ] **Шаг 8: коммит**

```bash
git add backend/app/models/models.py backend/app/main.py backend/app/schemas/schemas.py backend/app/services/taxi_access.py backend/app/api/requests.py backend/test_taxi.py
git commit -m "feat(такси): кабинет по юр. лицу заявки, GreenEmpire получает внятный отказ"
```

---

### Task 3: Поездки из двух кабинетов

**Files:**
- Modify: `backend/app/services/taxi_rides.py`
- Test: `backend/test_taxi.py` (поправить блок 7, дописать проверку чужого кабинета)

**Interfaces:**
- Consumes: `taxi_yandex.list_rides(since, till, org)`, `TAXI_ORGS`, `token_for` (Task 1); поле `taxi_org` (Task 2).
- Produces: `taxi_rides.spread_rides(db, rides, org) -> int`, `taxi_rides.poll_and_store(db) -> int` (подпись прежняя).

- [ ] **Шаг 1: поправить и дописать тест**

В `backend/test_taxi.py`, в блоке 7, вызовы `spread_rides(db, rides)` заменить на
`spread_rides(db, rides, "МФД")`, а заявке-цели проставить кабинет:

```python
target = db.get(Request, created[0])
target.taxi_user_id = "u-100"
target.taxi_org = "МФД"
target.date_start = datetime.fromisoformat("2026-09-10T07:30:00+03:00").date()
target.date_end = datetime.fromisoformat("2026-09-12T19:10:00+03:00").date()
target.taxi_orders = None
db.commit()
```

и дописать в конец блока 7:

```python
# Поездка из ДРУГОГО кабинета не должна приклеиться: идентификатор сотрудника у Яндекса
# свой в каждом кабинете, и «u-100» в МФО — это не тот же человек, что «u-100» в МФД.
target.taxi_orders = None; db.commit()
touched_other = spread_rides(db, rides, "МФО"); db.commit(); db.refresh(target)
check("поездка из чужого кабинета не приклеилась к заявке",
      not target.taxi_orders and touched_other == 0,
      f"{touched_other} / {target.taxi_orders}")
spread_rides(db, rides, "МФД"); db.commit()

# Кабинет без заполненного ключа опрос пропускает молча, второй при этом опрашивается.
from app.services.taxi_rides import poll_and_store
asked = []
def _spy_rides(since, till, org):
    asked.append(org)
    return []
settings.TAXI_TOKEN_MFO = ""          # ключ второго кабинета не задан
with patch("app.services.taxi_rides.taxi.list_rides", _spy_rides):
    poll_and_store(db)
check("опрошен только кабинет с ключом", asked == ["МФД"], str(asked))
settings.TAXI_TOKEN_MFO = "ключ-мфо"
```

- [ ] **Шаг 2: убедиться, что тест падает**

Ожидается: `TypeError: spread_rides() takes 2 positional arguments but 3 were given`.

- [ ] **Шаг 3: раскладка и опрос по кабинетам**

В `backend/app/services/taxi_rides.py` заменить сигнатуру и начало `spread_rides`:

```python
def spread_rides(db: Session, rides: list[taxi.TaxiRide], org: str) -> int:
    """Раскладывает поездки ОДНОГО кабинета по заявкам. Возвращает число изменённых заявок.

    Поездка попадает в заявку, если совпал кабинет, совпал сотрудник И дата поездки
    укладывается в срок командировки (с тем же запасом в сутки, что и у выданного доступа).
    Кабинет сверяем обязательно: идентификатор сотрудника у Яндекса свой в каждом кабинете,
    и без этой проверки поездка сотрудника МФО приклеилась бы к заявке МФД при совпадении
    номера и дат. Поездка, не нашедшая заявки, пропускается МОЛЧА: у сотрудников бывают
    и некомандировочные поездки.
    """
    candidates = db.scalars(select(Request).where(
        Request.taxi_user_id.isnot(None), Request.taxi_org == org)).all()
```

и заменить `poll_and_store` на:

```python
def poll_and_store(db: Session) -> int:
    """Один проход опроса: поездки за последние сутки из КАЖДОГО кабинета → в заявки.

    Кабинет без заполненного ключа пропускается молча — это не сбой, а «ещё не подключили».
    """
    till = datetime.now().astimezone()
    since = till - timedelta(days=1)
    touched = 0
    for org in taxi.TAXI_ORGS:
        if taxi.token_for(org) is None:
            continue
        rides = taxi.list_rides(since, till, org)
        if rides:
            touched += spread_rides(db, rides, org)
    if touched:
        db.commit()
    return touched
```

- [ ] **Шаг 4: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_taxi.py
```

Ожидается: `FAIL: 0`.

- [ ] **Шаг 5: коммит**

```bash
git add backend/app/services/taxi_rides.py backend/test_taxi.py
git commit -m "feat(такси): поездки читаются из обоих кабинетов и не путаются между юр. лицами"
```

---

### Task 4: Экран

**Files:**
- Modify: `frontend/src/pages/RequestNew.tsx` (ярлык, значения, поведение переключателя)
- Modify: `frontend/src/pages/RequestDetail.tsx:366` (ярлык в «Данных заявки»)
- Modify: `backend/app/services/notify.py:128` (ярлык в письмах)

**Interfaces:**
- Consumes: правило «такси только у МФД и МФО» (Task 1) — на экране повторяется списком, сервер проверяет сам.

- [ ] **Шаг 1: список юр. лиц и ярлык в форме**

В `frontend/src/pages/RequestNew.tsx` заменить блок поля плательщика:

```tsx
          <Col span={8}>
            <Form.Item name="payer" label="Юридическое лицо"
              tooltip="Организация-плательщик: нужна бухгалтерии для закрывающих документов и определяет кабинет корпоративного такси">
              <Select allowClear placeholder="Выберите"
                onChange={(v) => { if (!TAXI_ORGS.includes(v)) form.setFieldsValue({ taxi_wanted: false }) }}
                options={[{ value: 'МФД' }, { value: 'МФО' }, { value: 'GreenEmpire' }]} />
            </Form.Item>
          </Col>
```

и добавить рядом с прочими константами в начале файла (после импортов):

```tsx
// Юр. лица, у которых есть кабинет корпоративного такси. Список повторяет серверный
// (integrations/taxi_yandex.py::TAXI_ORGS) — он здесь только чтобы гасить переключатель;
// настоящую проверку делает сервер.
const TAXI_ORGS = ['МФД', 'МФО']
```

- [ ] **Шаг 2: переключатель такси гаснет для GreenEmpire**

В том же файле заменить блок переключателя на:

```tsx
          <Col span={6}>
            <Form.Item noStyle shouldUpdate={(a, b) => a.payer !== b.payer}>
              {({ getFieldValue }) => {
                const org = getFieldValue('payer')
                const allowed = TAXI_ORGS.includes(org)
                return (
                  <Form.Item name="taxi_wanted" valuePropName="checked" label="Корпоративное такси"
                    extra={org && !allowed ? `Для ${org} корпоративное такси не подключено` : undefined}
                    tooltip="Портал откроет вам корпоративную оплату в приложении Яндекс Go на даты командировки. Машину закажете сами в приложении. Если сейчас откажетесь — сможете подключить позже в карточке заявки.">
                    <Switch disabled={!allowed} checkedChildren="нужно" unCheckedChildren="не нужно" />
                  </Form.Item>
                )
              }}
            </Form.Item>
          </Col>
```

Переключатель сбрасывается в «не нужно» при выборе юр. лица без кабинета — это делает
`onChange` у поля юр. лица (шаг 1). Иначе человек отправил бы заявку с невыполнимой просьбой.

- [ ] **Шаг 3: ярлык в карточке и в письмах**

В `frontend/src/pages/RequestDetail.tsx` строка 366:

```tsx
              <Descriptions.Item label="Юридическое лицо">{req.payer ?? '—'}</Descriptions.Item>
```

В `backend/app/services/notify.py` строка 128:

```python
        ("Юридическое лицо", req.payer or "—"),
```

- [ ] **Шаг 4: старое значение принимается на входе**

В `backend/app/schemas/schemas.py` заменить множество допустимых значений:

```python
# Юр. лица компании. «ИП Бордей» — прежнее название GreenEmpire: из выбора оно убрано,
# но на входе принимается, иначе перестали бы открываться и сохраняться старые заявки.
PAYERS = {"МФД", "МФО", "GreenEmpire", "ИП Бордей"}
```

- [ ] **Шаг 5: сборка и проверка глазами**

```powershell
Set-Location C:\TravelmartIntegration\frontend; npm run build
```

Поднять сервер на свободном порту (`.venv\Scripts\python.exe -m uvicorn app.main:app --port 8127`),
открыть форму создания заявки и проверить: ярлык «Юридическое лицо», три значения;
при выборе GreenEmpire переключатель такси гаснет с пояснением и сбрасывается, если был
включён; при МФД/МФО — работает как раньше. Тестовые заявки удалить.

- [ ] **Шаг 6: коммит**

```bash
git add frontend/src/pages/RequestNew.tsx frontend/src/pages/RequestDetail.tsx backend/app/services/notify.py backend/app/schemas/schemas.py
git commit -m "feat(интерфейс): поле «Юридическое лицо», у GreenEmpire такси недоступно"
```

---

### Task 5: Документация и полный прогон

**Files:**
- Modify: `CLAUDE.md`, `docs/КОНТЕКСТ — передача агенту.md`,
  `docs/Карта функционала (рабочий список).md`

- [ ] **Шаг 1: полный прогон дважды**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
$names = Get-ChildItem test_*.py | ForEach-Object { $_.BaseName } | Where-Object { $_ -ne 'test_email' }
foreach ($pass in 1,2) {
  $bad=@()
  foreach ($t in $names) { & '.\.venv\Scripts\python.exe' "$t.py" > $null 2>&1; if ($LASTEXITCODE -ne 0) { $bad += $t } }
  Write-Host "Прогон $pass — красных: $($bad.Count) $($bad -join ', ')"
}
```

Ожидается: красный только `test_admin_panel` (чужая причина — два администратора в базе).
Любой другой красный чинить здесь.

- [ ] **Шаг 2: обновить CLAUDE.md**

В блоке «### ✅ Корпоративное такси — ВОЗВРАЩЕНО в проект (решение владельца 2026-08-03)»
заменить строку про ожидание ключа и дописать про юр. лица:

```markdown
- **Юр. лицо заявки решает, из какого кабинета оплата.** Поле «За счёт средств»
  переименовано в **«Юридическое лицо»**, значения: **МФД, МФО, GreenEmpire**.
  «ИП Бордей» = GreenEmpire (одно юр. лицо); старое название убрано из выбора, но
  принимается на входе — иначе перестали бы открываться уже созданные заявки.
  У GreenEmpire кабинета нет: такси ему недоступно, отказ проверяется в трёх местах
  на сервере (создание заявки, кнопка «Подключить», само подключение), а не только
  гашением переключателя в браузере.
- **Ключей два**: `TAXI_TOKEN_MFD` и `TAXI_TOKEN_MFO` (плюс необязательные
  `TAXI_CLIENT_ID_*`). Прежний одиночный `TAXI_TOKEN` удалён: настройка-призрак рано или
  поздно была бы заполнена «на всякий случай» и увела заказ не в тот кабинет.
  Выбор ключа — одной функцией `taxi_yandex.token_for(org)`.
- ⚠️ **Идентификатор сотрудника у Яндекса свой в КАЖДОМ кабинете.** Поэтому в заявке
  запоминается `taxi_org`, опрос идёт по каждому кабинету отдельно, а поездки
  раскладываются с проверкой кабинета — иначе поездка сотрудника МФО приклеилась бы
  к заявке МФД при совпадении номера и дат.
- Заявка за счёт GreenEmpire, если её создадут, дойдёт до оформления и остановится
  («Титул» и 1С только для МФД/МФО) — как и сегодняшний «ИП Бордей». Решение владельца
  03.08.2026: не дорабатывать, заявок за счёт этого юр. лица пока не заводят.
```

- [ ] **Шаг 3: контекст и карта**

В `docs/КОНТЕКСТ — передача агенту.md` в строке таблицы про такси заменить текст на:
`| Корпоративное такси (`TAXI_ENABLED=false`) | ДВА ключа кабинетов от владельца: МФД и МФО (у GreenEmpire кабинета нет) |`

В `docs/Карта функционала (рабочий список).md` в пункт «### 8а. Корпоративное такси»
дописать строку:

```markdown
- Юр. лицо заявки («Юридическое лицо»: МФД / МФО / GreenEmpire) определяет кабинет и ключ.
  У GreenEmpire кабинета нет — такси недоступно, отказ проверяется на сервере.
```

- [ ] **Шаг 4: коммит**

```bash
git add CLAUDE.md "docs/КОНТЕКСТ — передача агенту.md" "docs/Карта функционала (рабочий список).md"
git commit -m "docs: юр. лицо заявки и два кабинета такси"
```

- [ ] **Шаг 5: сказать владельцу, что от него нужно**

Простыми словами: прислать **два** ключа — кабинета МФД и кабинета МФО; вписать их
в `.env` (`TAXI_TOKEN_MFD`, `TAXI_TOKEN_MFO`); запустить `check_taxi.py` — он проверит оба
кабинета по очереди; перезапустить портал; Ctrl+F5 в браузере. Ветку отправить на GitHub.
