# Фактические данные о брони: план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Шаги — чекбоксы.

**Goal:** Единая точка входа для фактических данных о брони: пересчёт лимитов на факте, остановка заявки до пояснения сотрудника, фиксация расхождения после согласования.

**Architecture:** Новый сервис `services/booking_fact.py` — единственное место, куда попадают фактические данные о брони (сегодня от офис-менеджера при финализации, завтра от API Демлинк). Он сам сохраняет факт, пересчитывает лимиты и решает: остановить заявку (если она ещё согласуется) или только зафиксировать расхождение. Машина состояний получает одну проверку, интерфейс — блок расхождения с формой пояснения.

**Tech Stack:** Python 3.12 + FastAPI + SQLAlchemy (SQLite), React + TypeScript + Ant Design.

**Spec:** `docs/superpowers/specs/2026-07-27-booking-fact-design.md`

## Global Constraints

- Python — ТОЛЬКО `C:\TravelmartIntegration\backend\.venv\Scripts\python.exe`. Системный не использовать.
- Запуск тестов (PowerShell): `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' <файл>`
- Тесты — отдельные скрипты со счётчиком OK/FAIL, НЕ pytest.
- Комментарии и тексты — на русском.
- Ветка `feature/booking-fact`, коммит после каждой задачи.
- Новых зависимостей не добавлять (только стандартная библиотека и уже установленное).
- Принцип ponytail: минимальный работающий код, без абстракций «на будущее».
- **Объём — только проект 1.** НЕ делаем: клиент API Демлинк, SSO, эндпоинт приёма сигнала, передачу решений согласования в их систему.
- Сбой отправки письма не должен ронять применение факта; сбой применения факта не должен ронять финализацию оформления.
- На порту 8000 работает портал владельца: не останавливать его и не занимать этот порт.

## File Structure

| Файл | Ответственность |
|---|---|
| `docs/Демлинк — что нужно для интеграции.md` (создать) | Список запросов к партнёру, владелец отправляет как есть |
| `backend/app/services/booking_fact.py` (создать) | `BookingFact`, `apply_booking_fact`, `needs_fact_explanation` |
| `backend/app/models/models.py` (изменить) | две колонки заявки: `booking_fact`, `fact_over_limit_comment` |
| `backend/app/main.py` (изменить) | добавление колонок в существующую базу |
| `backend/app/services/workflow.py` (изменить) | одна проверка: нельзя согласовать без пояснения |
| `backend/app/api/requests.py` (изменить) | эндпоинт пояснения + вывод новых полей в карточке |
| `backend/app/schemas/schemas.py` (изменить) | `FactCommentIn` + три поля в `RequestOut` |
| `backend/app/services/booking_finalize.py` (изменить) | вызов точки входа при финализации |
| `frontend/src/pages/RequestDetail.tsx` (изменить) | блок расхождения и форма пояснения |
| `backend/test_booking_fact.py` (создать) | проверки сервиса и потока |

---

## Task 1: Документ-запрос к Демлинк

Идёт первой: владелец отправляет его партнёру сразу, не дожидаясь кода. Чем раньше Демлинк получит список, тем раньше дадут доступ.

**Files:**
- Create: `docs/Демлинк — что нужно для интеграции.md`

**Interfaces:**
- Consumes: ничего.
- Produces: ничего для кода.

- [ ] **Step 1: Создать `docs/Демлинк — что нужно для интеграции.md`**

````markdown
# Демлинк — что нужно для интеграции (запрос партнёру)

Составлено 2026-07-27. Этот файл можно отправить в Демлинк как есть.

## Коротко о задаче с нашей стороны

У нас есть внутренний портал согласования командировок. Сотрудник заполняет заявку
у нас, заявка проходит согласование (руководитель отдела → генеральный директор),
после чего оформляются билеты.

Что мы хотим получить от интеграции:

1. **Единый ввод данных.** Сотрудник заполняет маршрут и даты ОДИН раз — в нашем портале.
   Дальше он переходит на вашу платформу по ссылке, где маршрут и его данные уже
   подставлены, и только выбирает конкретный поезд, рейс или отель.
2. **Автоматический возврат данных.** Фактические данные брони (даты, маршрут, стоимость,
   класс) и PDF-билеты приходят к нам сами, без ручного ввода.

Согласование остаётся полностью на нашей стороне — передавать вам решения
«согласовано / отказано» мы не планируем.

## Что нам нужно от вас

### 1. Доступ
- Адрес тестовой среды и учётные данные для неё.
- Как получать токен авторизации: адрес метода, срок жизни токена, ограничения
  по частоте запросов.

### 2. Документация в скачиваемом виде
Нужны **Postman-коллекция или PDF** по четырём темам:
- авторизация;
- `GetReservationDetailsV3` (полные данные по командировке/заказу);
- Callback;
- SSO / DataService.

Это важный пункт: открытая вики Corteos отдаётся программам в обрезанном виде — из неё
видны названия методов, но не точные адреса и не форматы данных. Писать код по ней нельзя.

### 3. Callback — как именно устроен
- Вы присылаете сами данные или только сигнал «готово, забирайте»?
- Есть ли в сигнале наш собственный номер командировки (`OuterId`)?
- Что происходит при недоставке — повторяете ли попытку и сколько раз?
- Как регистрируется адрес приёма на нашей стороне?

### 4. SSO / DataService — предзаполнение
- Какие поля принимает ссылка перехода для предзаполнения маршрута
  (города, даты, сегменты поездки)?
- Какие поля принимаются для данных сотрудника (ФИО русскими и латинскими буквами,
  дата рождения, документы, контакты)?
- Что обязательно, а что можно не передавать?

### 5. Документы
- Выгружаются ли по API PDF-билетов и ваучеров отеля? В каком виде (ссылка или файл)?

### 6. Требования к нам
- Нужен ли наш внешний статический IP-адрес для белого списка?
- Обязателен ли HTTPS для адреса приёма сигнала?

### 7. Организационное
- Что именно предоставляется бесплатно (API, SSO, тестовая среда, поддержка) — просим
  подтвердить письменно.
- Контакт технического специалиста, которому можно задавать вопросы по ходу работы.
- Ориентировочные сроки подключения.

## Что готово с нашей стороны

Портал уже умеет принимать фактические данные о брони и сверять их с корпоративными
лимитами. Как только появится доступ к вашему API, подключение сводится к одному
переходнику — переделывать процесс не потребуется.
````

- [ ] **Step 2: Коммит**

```bash
git add "docs/Демлинк — что нужно для интеграции.md"
git commit -m "docs(демлинк): запрос партнёру — что нужно для интеграции"
```

---

## Task 2: Сервис фактических данных

**Files:**
- Create: `backend/app/services/booking_fact.py`
- Modify: `backend/app/models/models.py`, `backend/app/main.py`
- Test: `backend/test_booking_fact.py`

**Interfaces:**
- Consumes: `services/limits.py::check_limits(*, category, destination_city, origin_city="Москва", transport_type, transport_class, transport_cost, accommodation_cost) -> dict` с ключами `overall` (`within`/`exceeded`/`insufficient`/`not_checked`) и `lines`; `services/audit.py::log_action(db, action, details="", request_id=None, user=None)`; `services/notify.py::notify_stage(db, req, role_key, subject, intro, extra_rows=None)`.
- Produces: `BookingFact` (dataclass), `apply_booking_fact(db, req, fact: BookingFact, actor=None) -> dict` с ключами `applied: bool, overall: str|None, blocked: bool, reason: str`, `needs_fact_explanation(req) -> bool`. Задачи 3–5 пользуются именно этими именами.

- [ ] **Step 1: Колонки заявки — `backend/app/models/models.py`**

Найти строку с `limit_result` в классе `Request`:

```python
    over_limit_comment: Mapped[str | None] = mapped_column(Text)             # обязательный комментарий при превышении
    limit_result: Mapped[dict | None] = mapped_column(JSON)                  # снимок результата проверки лимитов
```

Добавить сразу после неё:

```python
    # Фактические данные о брони (от офис-менеджера, позже — из API партнёра) вместе
    # с пересчитанным на них результатом проверки лимитов. Плановые цифры выше не трогаем —
    # иначе расхождение план/факт будет не с чем сравнить.
    booking_fact: Mapped[dict | None] = mapped_column(JSON)
    fact_over_limit_comment: Mapped[str | None] = mapped_column(Text)        # пояснение по фактическому превышению
```

- [ ] **Step 2: Добавление колонок в существующую базу — `backend/app/main.py`**

Найти цикл добавления колонок и дописать две последние строки в кортеж:

```python
    for _col in (
        "employee_id INTEGER", "dept_head_name VARCHAR(200)", "dept_head_email VARCHAR(200)",
        "trip_composition VARCHAR(30)", "transport_type VARCHAR(20)", "transport_class VARCHAR(30)",
        "transport_cost FLOAT", "accommodation_cost FLOAT", "over_limit_comment TEXT",
        "limit_result JSON",
        "booking_fact JSON", "fact_over_limit_comment TEXT",
    ):
```

- [ ] **Step 3: Написать падающий тест — `backend/test_booking_fact.py`**

```python
# -*- coding: utf-8 -*-
"""Тесты фактических данных о брони: пересчёт лимитов, блокировка, пояснение.
Запуск: python test_booking_fact.py"""
import io, sys
from datetime import date, timedelta
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa
from app.core.config import settings
settings.ONEC_ENABLED = False

from sqlalchemy import select
from app.models.db import SessionLocal
from app.models.models import User, Role, Request, Stage, FileRecord
from app.schemas.schemas import RequestCreateIn
from app.api.requests import create_request
from app.services.booking_fact import BookingFact, apply_booking_fact, needs_fact_explanation

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()
director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
d1 = date.today() + timedelta(days=9); d2 = d1 + timedelta(days=2)
created = []

def _mk(stage=Stage.DEPT_HEAD_REVIEW):
    """Заявка «в пределах лимитов» на нужном этапе (сотрудник вне справочника → категория staff)."""
    data = RequestCreateIn(
        employee_name="Антипов Степан Александрович", payer="МФД",
        destination_city="Санкт-Петербург", date_start=d1, date_end=d2,
        purpose="Решение рабочих вопросов", trip_composition="билеты и отель",
        transport_type="ж/д", transport_class="купе",
        transport_cost=6000, accommodation_cost=5000)
    out = create_request(data, db, director); created.append(out["id"])
    r = db.get(Request, out["id"]); r.stage = stage; db.commit()
    return r

print("=== 1. Факт в пределах лимитов — заявка не блокируется ===")
r1 = _mk()
res = apply_booking_fact(db, r1, BookingFact(
    trip_number="7100001", destination_city="Санкт-Петербург",
    transport_type="ж/д", transport_class="купе",
    transport_cost=6200, accommodation_cost=5000)); db.commit()
check("факт применён", res["applied"] is True, res)
check("итог within", res["overall"] == "within", res)
check("не заблокировано", res["blocked"] is False, res)
check("пояснение не требуется", needs_fact_explanation(r1) is False)
check("снимок сохранён", bool(r1.booking_fact) and r1.booking_fact["fact"]["trip_number"] == "7100001")

print("=== 2. Превышение на этапе согласования — заявка встаёт ===")
r2 = _mk()
res = apply_booking_fact(db, r2, BookingFact(
    trip_number="7100002", transport_type="ж/д", transport_class="купе",
    transport_cost=25000, accommodation_cost=5000)); db.commit()
check("итог exceeded", res["overall"] == "exceeded", res)
check("заблокировано", res["blocked"] is True, res)
check("требуется пояснение", needs_fact_explanation(r2) is True)

print("=== 3. Повторный тот же факт ничего не меняет ===")
r2.fact_over_limit_comment = "Не было мест дешевле"; db.commit()
res = apply_booking_fact(db, r2, BookingFact(
    trip_number="7100002", transport_type="ж/д", transport_class="купе",
    transport_cost=25000, accommodation_cost=5000)); db.commit()
check("повтор не применён", res["applied"] is False, res)
check("пояснение НЕ сброшено", (r2.fact_over_limit_comment or "") == "Не было мест дешевле")

print("=== 4. Новый (изменившийся) факт сбрасывает пояснение ===")
res = apply_booking_fact(db, r2, BookingFact(
    trip_number="7100002", transport_type="ж/д", transport_class="купе",
    transport_cost=30000, accommodation_cost=5000)); db.commit()
check("новый факт применён", res["applied"] is True, res)
check("пояснение сброшено", not (r2.fact_over_limit_comment or ""))

print("=== 5. Превышение после согласования — фиксируем, но не блокируем ===")
r3 = _mk(stage=Stage.OFFICE_MANAGER)
res = apply_booking_fact(db, r3, BookingFact(
    trip_number="7100003", transport_type="ж/д", transport_class="купе",
    transport_cost=25000, accommodation_cost=5000)); db.commit()
check("факт применён", res["applied"] is True, res)
check("итог exceeded", res["overall"] == "exceeded", res)
check("НЕ заблокировано (уже согласовано)", res["blocked"] is False, res)

print("=== 6. На терминальном этапе факт не применяется ===")
r4 = _mk(stage=Stage.SBIS_SIGNING)
res = apply_booking_fact(db, r4, BookingFact(trip_number="7100004", transport_cost=99000)); db.commit()
check("не применён", res["applied"] is False, res)
check("снимок не появился", not r4.booking_fact)

for _id in created:
    r = db.get(Request, _id)
    if r:
        for dec in r.decisions: db.delete(dec)
        for f in db.scalars(select(FileRecord).where(FileRecord.request_id == _id)).all(): db.delete(f)
        db.delete(r)
db.commit()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Step 4: Запустить — тест должен упасть**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_booking_fact.py`
Expected: падение с `ModuleNotFoundError` / `ImportError` про `app.services.booking_fact`.

- [ ] **Step 5: Создать `backend/app/services/booking_fact.py`**

```python
"""Фактические данные о брони: сохранение, пересчёт лимитов, требование пояснения.

Единая точка входа для всего, что приходит извне о РЕАЛЬНОЙ броне. Сегодня её вызывает
ручной ввод офис-менеджера при финализации оформления; когда подключат API Демлинк
(платформа Corteos) — тот же вызов сделает приёмник их сигнала. Вызывающие про лимиты
не знают: функция сама сохраняет факт, пересчитывает и решает, что делать дальше.

Два случая:
  • заявка ещё согласуется → превышение ОСТАНАВЛИВАЕТ её до пояснения сотрудника;
  • заявка уже согласована → билеты куплены, останавливать нечего: только фиксируем.
"""
import logging
from dataclasses import dataclass, asdict
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models.models import Request, Stage, Employee
from app.services.audit import log_action
from app.services.limits import check_limits
from app.services.notify import notify_stage

log = logging.getLogger("portal.fact")

# Этапы, на которых заявка ещё согласуется: здесь превышение по факту останавливает её.
APPROVAL_STAGES = (Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW)
# Терминальные этапы: заявка закрыта, задним числом её не меняем.
FINAL_STAGES = (Stage.REJECTED, Stage.SBIS_SIGNING)


@dataclass
class BookingFact:
    """Фактические данные о броне. Любое поле может быть пустым — чего нет,
    возьмём из плановых значений заявки."""
    trip_number: str | None = None
    date_departure: date | None = None
    date_arrival: date | None = None
    destination_city: str | None = None
    transport_type: str | None = None
    transport_class: str | None = None
    transport_cost: float | None = None
    accommodation_cost: float | None = None


def _fingerprint(fact: BookingFact) -> str:
    """Отпечаток факта — отличает повторный сигнал от изменившихся данных."""
    return "|".join(str(v) for v in (
        fact.trip_number, fact.date_departure, fact.date_arrival, fact.destination_city,
        fact.transport_type, fact.transport_class, fact.transport_cost,
        fact.accommodation_cost))


def needs_fact_explanation(req: Request) -> bool:
    """Заявка ждёт пояснения: по факту превышение, а пояснения сотрудника нет."""
    snap = req.booking_fact or {}
    exceeded = (snap.get("limit_result") or {}).get("overall") == "exceeded"
    return bool(exceeded) and not (req.fact_over_limit_comment or "").strip()


def _safe_notify(db: Session, req: Request, role_key: str, subject: str, intro: str) -> None:
    """Письмо не должно ронять применение факта (тот же принцип, что у почты и 1С)."""
    try:
        notify_stage(db, req, role_key, subject, intro)
    except Exception:
        log.exception("Письмо о фактической броне не отправлено (заявка %s)", req.id)


def apply_booking_fact(db: Session, req: Request, fact: BookingFact, actor=None) -> dict:
    """Сохраняет факт, пересчитывает лимиты и решает, останавливать ли заявку."""
    if req.stage in FINAL_STAGES:
        log_action(db, "Факт брони не применён",
                   f"заявка на этапе «{Stage.TITLES.get(req.stage, req.stage)}»", req.id, actor)
        return {"applied": False, "overall": None, "blocked": False, "reason": "заявка закрыта"}

    prev = req.booking_fact or {}
    fingerprint = _fingerprint(fact)
    if prev.get("fingerprint") == fingerprint:
        # повтор сигнала: молча выходим, иначе сбросили бы пояснение сотрудника
        log_action(db, "Факт брони: повтор", "данные не изменились — пропущено", req.id, actor)
        return {"applied": False, "overall": (prev.get("limit_result") or {}).get("overall"),
                "blocked": needs_fact_explanation(req), "reason": "повтор"}

    # Категория сотрудника — как при создании заявки.
    employee = db.get(Employee, req.employee_id) if req.employee_id else None
    category = employee.category if employee else Employee.CAT_STAFF

    # Чего нет в факте — берём плановое из заявки, иначе получим ложное «недостаточно данных».
    result = check_limits(
        category=category,
        destination_city=fact.destination_city or req.destination_city,
        transport_type=fact.transport_type or req.transport_type,
        transport_class=fact.transport_class or req.transport_class,
        transport_cost=(fact.transport_cost if fact.transport_cost is not None
                        else req.transport_cost),
        accommodation_cost=(fact.accommodation_cost if fact.accommodation_cost is not None
                            else req.accommodation_cost),
    )

    req.booking_fact = {
        "fingerprint": fingerprint,
        "received_at": datetime.now().isoformat(timespec="seconds"),
        "fact": {k: (v.isoformat() if isinstance(v, date) else v)
                 for k, v in asdict(fact).items()},
        "limit_result": result,
    }
    # данные изменились — прежнее пояснение к ним больше не относится
    req.fact_over_limit_comment = None

    exceeded = result["overall"] == "exceeded"
    blocked = exceeded and req.stage in APPROVAL_STAGES

    if blocked:
        _safe_notify(db, req, "employee",
                     f"Заявка №{req.id}: превышение лимитов по фактической броне",
                     "По фактическим данным брони обнаружено превышение лимитов. Откройте "
                     "заявку и поясните причину — без пояснения её нельзя согласовать.")
        log_action(db, "Факт брони: превышение лимитов",
                   "заявка остановлена до пояснения сотрудника", req.id, actor)
    elif exceeded:
        _safe_notify(db, req, "director",
                     f"Заявка №{req.id}: фактические расходы превысили лимиты",
                     "Командировка уже согласована и оформляется. Фактические данные брони "
                     "превысили лимиты — письмо информационное, действий не требуется.")
        log_action(db, "Факт брони: превышение после согласования",
                   "заявка не останавливается — билеты уже оформляются", req.id, actor)
    else:
        log_action(db, "Факт брони применён", f"итог проверки лимитов: {result['overall']}",
                   req.id, actor)

    return {"applied": True, "overall": result["overall"], "blocked": blocked, "reason": ""}
```

- [ ] **Step 6: Запустить тест — должен пройти**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_booking_fact.py`
Expected: `ИТОГО: OK=15, FAIL=0`.

- [ ] **Step 7: Коммит**

```bash
git add backend/app/services/booking_fact.py backend/app/models/models.py backend/app/main.py backend/test_booking_fact.py
git commit -m "feat(факт): точка входа для фактических данных брони — пересчёт лимитов и снимок"
```

---

## Task 3: Блокировка согласования, эндпоинт пояснения, вывод в карточке

**Files:**
- Modify: `backend/app/services/workflow.py`, `backend/app/api/requests.py`, `backend/app/schemas/schemas.py`
- Test: `backend/test_booking_fact.py` (дополнить)

**Interfaces:**
- Consumes: `services/booking_fact.py::needs_fact_explanation(req) -> bool`, `apply_booking_fact(db, req, fact, actor=None) -> dict`, `BookingFact` (задача 2).
- Produces: эндпоинт `POST /api/requests/{id}/fact-comment` (тело `{"comment": str}`); в карточке появляются поля `booking_fact`, `fact_over_limit_comment`, `needs_fact_explanation` — их использует задача 5 (интерфейс).

- [ ] **Step 1: Проверка в машине состояний — `backend/app/services/workflow.py`**

Добавить импорт рядом с существующими импортами сервисов:

```python
from app.services.booking_fact import needs_fact_explanation
```

В функции `perform_action`, сразу ПОСЛЕ проверки роли (блок `if required_role and user.role != required_role:` с его `raise`) и ДО строки `comment = (comment or "").strip() or None`, вставить:

```python
    # Превышение лимитов по ФАКТИЧЕСКОЙ броне останавливает движение вперёд: согласовать
    # нельзя, пока сотрудник не пояснит причину. Отказ и возврат при этом разрешены —
    # иначе заявка с молчащим сотрудником зависла бы навсегда.
    if action == "approve" and needs_fact_explanation(req):
        raise WorkflowError(
            "По фактическим данным брони обнаружено превышение лимитов. Заявку нельзя "
            "согласовать, пока командируемый сотрудник не пояснит причину превышения.")
```

- [ ] **Step 2: Схемы — `backend/app/schemas/schemas.py`**

В классе `RequestOut` найти строку `limit_result: dict | None = None` и добавить сразу после неё:

```python
    # Фактическая бронь: снимок факта + пересчёт лимитов, пояснение и признак «ждём пояснения»
    booking_fact: dict | None = None
    fact_over_limit_comment: str | None = None
    needs_fact_explanation: bool = False
```

В конец файла добавить схему запроса:

```python
class FactCommentIn(BaseModel):
    """Пояснение сотрудника, почему фактическая бронь превысила лимиты."""
    comment: str
```

- [ ] **Step 3: Вывод новых полей — `backend/app/api/requests.py`**

В импорт схем добавить `FactCommentIn`:

```python
from app.schemas.schemas import (
    RequestCreateIn, RequestOut, RequestDetailOut, DecisionOut, TimelineStep, ActionIn,
    FactCommentIn,
)
```

В функции `_request_out` найти строку с `limit_result` и добавить после неё:

```python
        "over_limit_comment": req.over_limit_comment, "limit_result": req.limit_result,
        "booking_fact": req.booking_fact,
        "fact_over_limit_comment": req.fact_over_limit_comment,
        "needs_fact_explanation": _needs_fact_explanation(req),
```

Рядом с `_request_out` (выше неё) добавить тонкую обёртку, чтобы не тянуть импорт наверх файла:

```python
def _needs_fact_explanation(req: Request) -> bool:
    from app.services.booking_fact import needs_fact_explanation
    return needs_fact_explanation(req)
```

- [ ] **Step 4: Эндпоинт пояснения — `backend/app/api/requests.py`**

Добавить в конец файла:

```python
@router.post("/{request_id}/fact-comment")
def add_fact_comment(request_id: int, data: FactCommentIn, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Пояснение сотрудника, почему фактическая бронь превысила лимиты.
    Пока пояснения нет, заявку нельзя согласовать (проверка в машине состояний)."""
    from app.services.booking_fact import needs_fact_explanation
    from app.services.visibility import is_traveler

    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    _require_view(db, user, req)
    # Командируемый, его руководитель или директор. Руководитель и директор допущены
    # намеренно: у реального сотрудника может не быть учётной записи (нет Active Directory),
    # и без этого запаса процесс встал бы намертво.
    if not (is_traveler(user, req) or user.role in (Role.DEPT_HEAD, Role.DIRECTOR)):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Пояснение по превышению может дать командируемый сотрудник, "
                            "его руководитель или генеральный директор.")
    if not needs_fact_explanation(req):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Пояснение не требуется: превышения лимитов по фактической "
                            "броне нет.")
    comment = (data.comment or "").strip()
    if not comment:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Пояснение не может быть пустым — укажите причину превышения.")

    req.fact_over_limit_comment = comment
    log_action(db, "Пояснение по превышению лимитов (факт)", comment[:300], req.id, user)
    notify_stage(db, req, "dept_head",
                 f"Заявка №{req.id}: сотрудник пояснил превышение лимитов",
                 f"Командируемый пояснил причину превышения: «{comment}». "
                 "Заявку можно рассматривать.")
    db.commit()
    return {"ok": True, "fact_over_limit_comment": req.fact_over_limit_comment,
            "needs_fact_explanation": False}
```

- [ ] **Step 5: Дополнить тест — `backend/test_booking_fact.py`**

Добавить ПЕРЕД блоком уборки (`for _id in created:`):

```python
print("=== 7. Блокировка согласования и пояснение через эндпоинт ===")
from fastapi import HTTPException as _HTTPExc
from app.services.workflow import perform_action, WorkflowError
from app.api.requests import add_fact_comment
from app.schemas.schemas import FactCommentIn

head = db.query(User).filter(User.role == Role.DEPT_HEAD).first()
r5 = _mk()
apply_booking_fact(db, r5, BookingFact(
    trip_number="7100005", transport_type="ж/д", transport_class="купе",
    transport_cost=25000, accommodation_cost=5000)); db.commit()

try:
    perform_action(db, r5, head, "approve", None, None); db.commit()
    check("согласование заблокировано", False, "исключения не было")
except WorkflowError as exc:
    check("согласование заблокировано (409)", exc.status_code == 409, exc.status_code)

try:
    add_fact_comment(r5.id, FactCommentIn(comment="   "), db, head)
    check("пустое пояснение отклонено", False, "исключения не было")
except _HTTPExc as exc:
    check("пустое пояснение отклонено (422)", exc.status_code == 422, exc.status_code)

out = add_fact_comment(r5.id, FactCommentIn(comment="Дешевле мест не было, поездка срочная"),
                       db, head)
check("пояснение сохранено", out["ok"] is True and not out["needs_fact_explanation"], out)

r5 = db.get(Request, r5.id)
perform_action(db, r5, head, "approve", None, None); db.commit()
check("после пояснения согласование прошло", r5.stage == Stage.DIRECTOR_REVIEW, r5.stage)

print("=== 8. Пояснение без превышения отклоняется ===")
r6 = _mk()
try:
    add_fact_comment(r6.id, FactCommentIn(comment="просто так"), db, head)
    check("пояснение без превышения отклонено", False, "исключения не было")
except _HTTPExc as exc:
    check("пояснение без превышения отклонено (409)", exc.status_code == 409, exc.status_code)

print("=== 9. Отказ работает даже при непоясненном превышении ===")
r7 = _mk()
apply_booking_fact(db, r7, BookingFact(
    trip_number="7100007", transport_type="ж/д", transport_class="купе",
    transport_cost=25000, accommodation_cost=5000)); db.commit()
perform_action(db, r7, head, "reject", "Поездка отменена", None); db.commit()
check("отказ прошёл несмотря на превышение", r7.stage == Stage.REJECTED, r7.stage)
```

- [ ] **Step 6: Прогон**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_booking_fact.py`
Expected: `ИТОГО: OK=22, FAIL=0`.

- [ ] **Step 7: Регрессия**

Run:

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
$py='C:\TravelmartIntegration\backend\.venv\Scripts\python.exe'
foreach ($t in 'test_backup.py','test_validation.py','test_finalize.py','test_visibility.py','test_module3.py','test_v40.py','test_ticketing.py') { & $py $t | Select-String 'ИТОГ' }
```

Expected: в каждом `FAIL=0`.

- [ ] **Step 8: Коммит**

```bash
git add backend/app/services/workflow.py backend/app/api/requests.py backend/app/schemas/schemas.py backend/test_booking_fact.py
git commit -m "feat(факт): блокировка согласования до пояснения + эндпоинт пояснения + поля в карточке"
```

---

## Task 4: Встраивание в финализацию оформления

**Files:**
- Modify: `backend/app/services/booking_finalize.py`
- Test: `backend/test_booking_fact.py` (дополнить)

**Interfaces:**
- Consumes: `services/booking_fact.py::BookingFact`, `apply_booking_fact(db, req, fact, actor=None) -> dict` (задача 2).
- Produces: ничего нового наружу — финализация начинает записывать факт как побочный эффект.

- [ ] **Step 1: Вызов точки входа — `backend/app/services/booking_finalize.py`**

В функции `finalize_from_booking`, сразу ПОСЛЕ проверок (после блока, который проверяет
`purpose`, и ДО строки с комментарием `# «Титул» из данных (без PDF-парсинга)`), вставить:

```python
    # Фактические данные брони: сверяем с лимитами и сохраняем расхождение план/факт.
    # Заявка здесь уже согласована, поэтому остановить её нечем — только фиксация.
    # Сбой сверки не имеет права прервать финализацию: «Титул», письма и 1С важнее.
    try:
        from app.services.booking_fact import BookingFact, apply_booking_fact
        apply_booking_fact(db, req, BookingFact(
            trip_number=booking.trip_number,
            date_departure=booking.date_departure,
            date_arrival=booking.date_arrival,
            destination_city=booking.destination_city,
            transport_type=req.transport_type,
            transport_class=req.transport_class,
            transport_cost=booking.transport_cost,
            accommodation_cost=req.accommodation_cost,
        ), actor=actor)
    except Exception:
        import logging
        logging.getLogger("portal.fact").exception(
            "Сверка фактической брони с лимитами не удалась (заявка %s)", req.id)
```

Вид и класс билета берём из заявки: в данных оформления их нет, а без них проверка класса
дала бы ложное «недостаточно данных».

- [ ] **Step 2: Дополнить тест — `backend/test_booking_fact.py`**

Добавить ПЕРЕД блоком уборки (`for _id in created:`):

```python
print("=== 10. Финализация оформления записывает факт ===")
from app.services.booking_finalize import BookingData, finalize_from_booking
r8 = _mk(stage=Stage.OFFICE_MANAGER)
finalize_from_booking(db, r8, BookingData(
    passenger="Антипов Степан Александрович", date_departure=d1, date_arrival=d2,
    destination_city="Санкт-Петербург", trip_number="7100008",
    transport_cost=25000), ticket_pdfs=None); db.commit()
check("факт записан при финализации", bool(r8.booking_fact), r8.booking_fact)
check("лимиты пересчитаны на факте",
      (r8.booking_fact or {}).get("limit_result", {}).get("overall") == "exceeded",
      (r8.booking_fact or {}).get("limit_result", {}).get("overall"))
check("финализация не остановлена", r8.stage == Stage.SBIS_SIGNING, r8.stage)
```

- [ ] **Step 3: Прогон**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_booking_fact.py`
Expected: `ИТОГО: OK=25, FAIL=0`.

- [ ] **Step 4: Регрессия финализации**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_finalize.py`
Expected: `FAIL=0`.

- [ ] **Step 5: Коммит**

```bash
git add backend/app/services/booking_finalize.py backend/test_booking_fact.py
git commit -m "feat(факт): финализация оформления сверяет фактические данные с лимитами"
```

---

## Task 5: Интерфейс — расхождение и форма пояснения

**Files:**
- Modify: `frontend/src/pages/RequestDetail.tsx`, `frontend/src/api.ts`

**Interfaces:**
- Consumes: поля карточки `booking_fact` (объект со свойствами `received_at`, `fact`, `limit_result`), `fact_over_limit_comment`, `needs_fact_explanation`; эндпоинт `POST /api/requests/{id}/fact-comment` с телом `{"comment": string}` (задача 3).
- Produces: ничего для других задач.

- [ ] **Step 1: Метод обращения к серверу — `frontend/src/api.ts`**

Найти, как оформлены существующие методы работы с заявкой (например `doAction` или
`setNotifyEmails`), и рядом добавить в том же стиле:

```ts
export const addFactComment = (id: number, comment: string) =>
  api.post(`/api/requests/${id}/fact-comment`, { comment })
```

Если экспорт в файле организован иначе (объект с методами) — добавить метод в том же виде,
не меняя стиль файла.

- [ ] **Step 2: Блок расхождения и форма — `frontend/src/pages/RequestDetail.tsx`**

Добавить в карточку заявки блок, который показывается, когда в ответе сервера есть
`booking_fact`. Содержимое:

- Заголовок «Фактические данные брони» и дата получения (`booking_fact.received_at`).
- Таблица «план → факт» по четырём строкам: стоимость билетов (`transport_cost` заявки →
  `booking_fact.fact.transport_cost`), проживание (`accommodation_cost` → то же из факта),
  класс билета, город назначения. Показывать строку только если факт по ней есть.
- Итог пересчёта лимитов `booking_fact.limit_result` — тем же способом, каким уже
  отображается плановый `limit_result` (цвет по значению `overall`, таблица `lines`).
  **Переиспользовать существующий код отображения**, а не писать второй такой же.
- Если `needs_fact_explanation` — заметная плашка «Заявка остановлена: требуется пояснение
  сотрудника, почему превышены лимиты» и поле ввода с кнопкой «Отправить пояснение»
  (`Input.TextArea` + `Button`). После успеха — `message.success` и перезагрузка карточки.
- Если пояснение уже есть (`fact_over_limit_comment`) — показывать его текстом
  «Пояснение сотрудника: …».

Поле ввода показывать только тем, кто имеет право писать: командируемый (`is_mine`),
роль `dept_head` или `director`. Остальным — только сведения.

Соблюдать правила дизайна проекта: объекты не смещаются при наведении, никакого размытия,
переходы плавные; для всплывающих сообщений использовать `AntdApp.useApp()`.

- [ ] **Step 3: Сборка**

Run (PowerShell): `Set-Location C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка проходит, ни одной строки `error TS`.

- [ ] **Step 4: Коммит**

```bash
git add frontend/src/pages/RequestDetail.tsx frontend/src/api.ts
git commit -m "feat(факт): блок расхождения план/факт и форма пояснения в карточке заявки"
```

---

## Self-Review

**Покрытие спеки:**
- Точка входа `apply_booking_fact` + `BookingFact` + `needs_fact_explanation` → Task 2.
- Случай 1 (блокировка до согласования) → Task 2 (расчёт `blocked`) + Task 3 (проверка в машине состояний). Отказ и возврат не блокируются → Task 3, шаг 1 и тест 9.
- Случай 2 (фиксация после согласования) → Task 2 (ветка `elif exceeded`) + тест 5, и живой путь через Task 4.
- Терминальные этапы → Task 2, тест 6.
- Хранение (две колонки, признак вычисляется) → Task 2, шаги 1–2 и функция `needs_fact_explanation`.
- Подстановка плановых значений вместо пустых полей факта → Task 2, шаг 5 (вызов `check_limits`).
- Форма пояснения (права, проверки, письмо, журнал) → Task 3, шаг 4; тесты 7–8.
- Повторы → Task 2 (сравнение отпечатка), тесты 3–4.
- Ошибки (письма не роняют применение; применение не роняет финализацию) → Task 2 (`_safe_notify`) и Task 4 (обёртка `try`).
- Кто вызывает сегодня → Task 4.
- Документ-запрос к Демлинк → Task 1.
- Проверка (семь сценариев спеки) → тесты 1–10 распределены по задачам 2–4; регрессия → Task 3, шаг 7 и Task 4, шаг 4.

**Скан заглушек:** «TBD/TODO» нет. Task 5, шаг 2 описан прозой, а не готовым кодом, — сознательно: он переиспользует существующее отображение лимитов в `RequestDetail.tsx`, и подставлять выдуманную разметку значило бы плодить второй такой же блок вместо переиспользования. Требования к содержимому, правам и дизайну заданы явно.

**Согласованность имён:** `BookingFact`, `apply_booking_fact`, `needs_fact_explanation` определены в Task 2 и используются в задачах 3–5 в том же написании. Поля карточки `booking_fact` / `fact_over_limit_comment` / `needs_fact_explanation` совпадают в модели (Task 2), схеме и выводе (Task 3), интерфейсе (Task 5). Ключи снимка (`fingerprint`, `received_at`, `fact`, `limit_result`) заданы в Task 2 и используются в тестах и интерфейсе.

**Замеченное при написании плана:** в данных оформления (`BookingData`) нет вида и класса билета, поэтому при финализации они берутся из заявки — иначе проверка класса дала бы ложное «недостаточно данных» на ровном месте. Это зафиксировано прямо в шаге Task 4.
