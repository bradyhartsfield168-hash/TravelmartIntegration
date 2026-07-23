# Модуль 2 — Видимость заявок по роли + вкладки: план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Каждый пользователь видит только положенные ему заявки (охват режется на сервере), разложенные по вкладкам с фильтром по отделу и поиском по ФИО.

**Architecture:** Новый сервис `visibility.py` — единственная точка правил охвата и вкладок (`can_view`, `in_queue`, `is_traveler`, отделы). API `requests.py` и `files.py` пропускают все чтения заявки через него и добавляют в список пометки `is_mine`/`in_my_queue`/`department`. Интерфейс `RequestsList.tsx` раскладывает уже отфильтрованный сервером список по вкладкам и делает фильтр/поиск поверх.

**Tech Stack:** Python 3.12 + FastAPI + SQLAlchemy (SQLite), React + TypeScript + Ant Design.

## Global Constraints

- Python с зависимостями — ТОЛЬКО venv: `C:\TravelmartIntegration\backend\.venv\Scripts\python.exe`. Системный python без зависимостей не использовать.
- Запуск тестов/скриптов бэкенда (PowerShell): `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' <файл>`.
- Проверка синтаксиса: `& '<venv python>' -m py_compile <файлы>`.
- Тесты — отдельные скрипты в `backend/` в стиле `backend/test_ticketing.py` (функция `check(name, cond)`, в конце `sys.exit(1 if fail else 0)`). Никакого pytest.
- Комментарии в коде и тексты интерфейса — на РУССКОМ.
- Стиль ponytail: минимальные изменения, без над-инженерии. Справочник и заявки небольшие — фильтровать в Python допустимо (кириллица в SQLite `lower()` не работает).
- Новых зависимостей не добавлять.
- Выполнять на отдельной ветке (не в `main`). Коммиты — по шагам плана.
- Роли (`app/models/models.py`, класс `Role`): `DEPT_HEAD`, `DIRECTOR`, `OFFICE_MANAGER`, `HR`, `EMPLOYEE`. Этапы (`Stage`): `DEPT_HEAD_REVIEW`, `DIRECTOR_REVIEW`, `OFFICE_MANAGER`, `HR_PROCESSING`, `SBIS_SIGNING`.

---

## Файловая структура

- Создать: `backend/app/services/visibility.py` — правила охвата/вкладок (одна точка правды).
- Создать: `backend/test_visibility.py` — тесты (логика + интеграция через функции API).
- Изменить: `backend/app/api/requests.py` — `list_requests` (охват+пометки), `get_request`/`do_action` (гейт охвата), `get_audit`, `get_notifications`, `available_actions`.
- Изменить: `backend/app/api/files.py` — `list_files`, `download_file` (гейт охвата).
- Изменить: `backend/app/schemas/schemas.py` — поля `is_mine`/`in_my_queue`/`department` в `RequestOut`.
- Изменить: `frontend/src/api.ts` — те же 3 поля в интерфейсе `RequestItem`.
- Изменить: `frontend/src/pages/RequestsList.tsx` — вкладки + фильтр по отделу + поиск по ФИО.

---

## Task 1: Сервис видимости (чистая логика)

**Files:**
- Create: `backend/app/services/visibility.py`
- Test: `backend/test_visibility.py`

**Interfaces:**
- Consumes: `app.services.employees.find_employee(db, full_name)`, модели `Request`, `Employee`, `User`, `Role`, `Stage`.
- Produces (используется в Task 2/3):
  - `viewer_department(db, user) -> str | None`
  - `request_department(db, req) -> str | None`
  - `is_traveler(user, req) -> bool`
  - `in_queue(user, req, viewer_dept, req_dept) -> bool`
  - `can_view(user, req, viewer_dept, req_dept) -> bool`
  - `annotate(db, user, req, viewer_dept) -> dict` (ключи `is_mine`, `in_my_queue`, `department`)

- [ ] **Step 1: Написать падающий тест** — `backend/test_visibility.py`

```python
# -*- coding: utf-8 -*-
"""Тесты видимости заявок (модуль 2). Запуск: python test_visibility.py"""
import io, sys
from datetime import date, timedelta
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  (миграции + сиды при импорте)
from app.models.db import SessionLocal
from app.models.models import User, Request, Role, Stage
from app.services.employees import find_employee
from app.services.visibility import (
    viewer_department, request_department, is_traveler, in_queue, can_view)

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()
d1 = date.today() + timedelta(days=5); d2 = d1 + timedelta(days=2)

# Реальные сотрудники из справочника (Виноградов — руководитель отдела Антипова)
antipov = find_employee(db, "Антипов Степан Александрович")
vino = find_employee(db, "Виноградов Алексей Евгеньевич")
check("сотрудники есть в справочнике", antipov is not None and vino is not None)
dept = vino.department

# Пользователи (в память, без сохранения — функциям хватает полей)
head = User(full_name="Виноградов Алексей Евгеньевич", email="vino@medfarmu.ru", role=Role.DEPT_HEAD)
staff = User(full_name="Антипов Степан Александрович", email="antipov@medfarmu.ru", role=Role.EMPLOYEE)
director = User(full_name="Бордей Николай", email="nikolay.bordey@medfarmu.ru", role=Role.DIRECTOR)
hr = User(full_name="HR-отдел", email="hr@medfarmu.ru", role=Role.HR)

# Заявка сотрудника отдела Виноградова
r_dept = Request(employee_name="Антипов Степан Александрович", employee_email="antipov@medfarmu.ru",
                 employee_id=antipov.id, destination_city="Санкт-Петербург", destination_country="Россия",
                 date_start=d1, date_end=d2, stage=Stage.DEPT_HEAD_REVIEW)
# Заявка чужого сотрудника (нет привязки к справочнику) на этапе директора
r_other = Request(employee_name="Иванов Иван Иванович", employee_email="ivanov@medfarmu.ru",
                  employee_id=None, destination_city="Казань", destination_country="Россия",
                  date_start=d1, date_end=d2, stage=Stage.DIRECTOR_REVIEW)

vd_head = viewer_department(db, head)
check("отдел вошедшего = отдел из справочника", vd_head == dept and dept is not None, vd_head)
check("отдел заявки = отдел командируемого", request_department(db, r_dept) == dept)
check("командируемый определяется по почте", is_traveler(staff, r_dept) is True)
check("не командируемый — False", is_traveler(head, r_dept) is False)

# Охват
check("руководитель видит заявку своего отдела", can_view(head, r_dept, vd_head, dept) is True)
check("руководитель НЕ видит чужую", can_view(head, r_other, vd_head, None) is False)
check("директор видит заявку на своём этапе", can_view(director, r_other, None, None) is True)
check("директор НЕ видит чужую не на своём этапе", can_view(director, r_dept, None, dept) is False)
check("HR видит любую", can_view(hr, r_other, None, None) is True)
check("сотрудник видит только свою", can_view(staff, r_dept, None, dept) is True)
check("сотрудник НЕ видит чужую", can_view(staff, r_other, None, None) is False)

# Очередь
check("заявка отдела в очереди руководителя", in_queue(head, r_dept, vd_head, dept) is True)
check("заявка на этапе директора в его очереди", in_queue(director, r_other, None, None) is True)
check("у HR очереди нет", in_queue(hr, r_other, None, None) is False)

db.close()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_visibility.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.visibility'`.

- [ ] **Step 3: Написать сервис** — `backend/app/services/visibility.py`

```python
"""Видимость заявок по роли (модуль 2). Единая точка правил охвата и вкладок.

Охват (что роли РАЗРЕШЕНО видеть):
  - HR, офис-менеджер — все заявки;
  - директор — заявки на его этапе (director_review) + свои;
  - руководитель отдела — заявки своего отдела + свои;
  - сотрудник — только свои (где он командируемый, по совпадению почты).
Правила используются и списком, и карточкой (защита от доступа к чужой заявке).
"""
from sqlalchemy.orm import Session

from app.models.models import Request, Employee, User, Role, Stage
from app.services.employees import find_employee


def viewer_department(db: Session, user: User) -> str | None:
    """Отдел вошедшего — по ФИО из справочника 1С (связка личность↔отдел)."""
    emp = find_employee(db, user.full_name)
    return emp.department if emp else None


def request_department(db: Session, req: Request) -> str | None:
    """Отдел командируемого в заявке (через ссылку на сотрудника справочника)."""
    if req.employee_id is None:
        return None
    emp = db.get(Employee, req.employee_id)
    return emp.department if emp else None


def is_traveler(user: User, req: Request) -> bool:
    """Вошедший — командируемый в заявке (по совпадению почты)."""
    a = (req.employee_email or "").strip().lower()
    b = (user.email or "").strip().lower()
    return bool(a) and a == b


def in_queue(user: User, req: Request, viewer_dept: str | None, req_dept: str | None) -> bool:
    """Заявка ждёт действия роли вошедшего (вкладка «На согласовании у меня»).
    Есть только у руководителя отдела и директора; у прочих всегда False."""
    if user.role == Role.DIRECTOR:
        return req.stage == Stage.DIRECTOR_REVIEW
    if user.role == Role.DEPT_HEAD:
        return req.stage == Stage.DEPT_HEAD_REVIEW and req_dept is not None and req_dept == viewer_dept
    return False


def can_view(user: User, req: Request, viewer_dept: str | None, req_dept: str | None) -> bool:
    """Разрешено ли вошедшему видеть заявку (охват — защита)."""
    if user.role in (Role.HR, Role.OFFICE_MANAGER):
        return True
    if user.role == Role.DIRECTOR:
        return req.stage == Stage.DIRECTOR_REVIEW or is_traveler(user, req)
    if user.role == Role.DEPT_HEAD:
        return (req_dept is not None and req_dept == viewer_dept) or is_traveler(user, req)
    return is_traveler(user, req)  # сотрудник и прочие — только свои


def annotate(db: Session, user: User, req: Request, viewer_dept: str | None) -> dict:
    """Пометки для интерфейса: моя / в моей очереди / отдел командируемого."""
    req_dept = request_department(db, req)
    return {
        "is_mine": is_traveler(user, req),
        "in_my_queue": in_queue(user, req, viewer_dept, req_dept),
        "department": req_dept,
    }
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_visibility.py`
Expected: PASS — `ИТОГО: OK=15, FAIL=0`.

- [ ] **Step 5: Коммит**

```bash
git add backend/app/services/visibility.py backend/test_visibility.py
git commit -m "feat(visibility): правила охвата и вкладок заявок (модуль 2)"
```

---

## Task 2: Охват и пометки в чтении заявок (список + карточка + действие)

**Files:**
- Modify: `backend/app/schemas/schemas.py` (класс `RequestOut`)
- Modify: `backend/app/api/requests.py` (`list_requests`, `get_request`, `do_action`)
- Test: `backend/test_visibility.py` (дополнить)

**Interfaces:**
- Consumes: `visibility.viewer_department`, `visibility.can_view`, `visibility.request_department`, `visibility.annotate`.
- Produces: `list_requests(db, user)` возвращает только заявки в охвате, каждая с полями `is_mine`/`in_my_queue`/`department`; `get_request` бросает 403 на чужую; `_request_detail(db, user, req)` — сборка детали без гейта (для `do_action`).

- [ ] **Step 1: Добавить поля в схему** — `backend/app/schemas/schemas.py`, в класс `RequestOut` (после `limit_result: dict | None = None`, перед `created_at`):

```python
    # Пометки видимости (модуль 2): проставляются в списке и карточке
    is_mine: bool = False
    in_my_queue: bool = False
    department: str | None = None
```

- [ ] **Step 2: Написать падающий тест** — дополнить `backend/test_visibility.py` перед `db.close()`:

```python
print("\n=== Интеграция: список и карточка через API ===")
from app.api.requests import list_requests, get_request, create_request, do_action
from app.schemas.schemas import RequestCreateIn, ActionIn
from fastapi import HTTPException

# Директор создаёт 2 заявки: одну на сотрудника отдела Виноградова, одну на чужого
created = []
data_a = RequestCreateIn(employee_name="Антипов Степан Александрович", payer="МФД",
    employee_email="antipov@medfarmu.ru", destination_city="Санкт-Петербург",
    date_start=d1, date_end=d2, purpose="Решение рабочих вопросов",
    trip_composition="билеты и отель", transport_type="ж/д", transport_class="купе",
    accommodation_cost=5000)
dir_user = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
hr_user = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
oa = create_request(data_a, db, dir_user); created.append(oa["id"])

# Пользователь-руководитель с ФИО из справочника (чтобы отдел определился)
head_user = db.query(User).filter(User.full_name == "Виноградов Алексей Евгеньевич").first()
if head_user is None:
    from app.core.security import hash_password
    head_user = User(full_name="Виноградов Алексей Евгеньевич", email="vino.head@medfarmu.ru",
                     role=Role.DEPT_HEAD, password_hash=hash_password("x"))
    db.add(head_user); db.commit(); db.refresh(head_user)

lst_hr = list_requests(db, hr_user)
check("HR видит созданную заявку", any(r["id"] == oa["id"] for r in lst_hr))
row = next(r for r in lst_hr if r["id"] == oa["id"])
check("в списке есть поле department", "department" in row)
check("в списке есть is_mine/in_my_queue", "is_mine" in row and "in_my_queue" in row)

lst_head = list_requests(db, head_user)
check("руководитель видит заявку своего отдела", any(r["id"] == oa["id"] for r in lst_head))
row_h = next(r for r in lst_head if r["id"] == oa["id"])
check("для руководителя заявка отдела на его этапе — в очереди", row_h["in_my_queue"] is True)

# Сотрудник-чужак не видит и получает 403 на карточке
stranger = db.query(User).filter(User.email == "irina.yudina@medfarmu.ru").first()  # офис-менеджер видит всё
# возьмём роль employee: используем staff-пользователя не из этой заявки
alien = User(full_name="Посторонний Человек", email="alien@medfarmu.ru", role=Role.EMPLOYEE,
             password_hash="x")
db.add(alien); db.commit(); db.refresh(alien)
lst_alien = list_requests(db, alien)
check("посторонний сотрудник не видит чужую в списке", all(r["id"] != oa["id"] for r in lst_alien))
try:
    get_request(oa["id"], db, alien)
    check("посторонний НЕ открывает чужую карточку", False, "не было исключения")
except HTTPException as e:
    check("посторонний получает 403 на чужой карточке", e.status_code == 403, e.status_code)

# Действие возвращает деталь даже если после перехода заявка вне охвата актора
# (директор согласует свою очередь → office_manager; ответ не должен упасть 403)
oa2 = create_request(data_a, db, dir_user); created.append(oa2["id"])
do_action(oa2["id"], ActionIn(action="approve", expected_stage=Stage.DEPT_HEAD_REVIEW), db, head_user)
res = do_action(oa2["id"], ActionIn(action="approve", expected_stage=Stage.DIRECTOR_REVIEW), db, dir_user)
check("после действия директора ответ отдаётся (не 403)", res["stage"] == Stage.OFFICE_MANAGER, res["stage"])

# Уборка
from app.models.models import Request as _R
for _id in created:
    r = db.get(_R, _id)
    if r:
        for d in r.decisions: db.delete(d)
        db.delete(r)
db.delete(alien); db.commit()
```

- [ ] **Step 3: Запустить — убедиться, что падает**

Run: `& '<venv python>' test_visibility.py`
Expected: FAIL — `ImportError`/`AttributeError` на `_request_detail` или несоответствие (list_requests ещё без охвата/полей).

- [ ] **Step 4: Реализовать в `backend/app/api/requests.py`**

Добавить импорт вверху (рядом с прочими `from app.services...`):

```python
from app.services.visibility import (
    viewer_department, request_department, can_view, annotate)
```

Заменить `list_requests` на:

```python
@router.get("", response_model=list[RequestOut])
def list_requests(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    viewer_dept = viewer_department(db, user)
    out = []
    for r in db.scalars(select(Request).order_by(Request.id.desc())).all():
        req_dept = request_department(db, r)
        if not can_view(user, r, viewer_dept, req_dept):
            continue
        d = _request_out(r)
        d.update(annotate(db, user, r, viewer_dept))
        out.append(d)
    return out
```

Добавить сборщик детали и переписать `get_request`:

```python
def _request_detail(db: Session, user: User, req: Request) -> dict:
    """Полная карточка заявки (данные + пометки + решения + ход согласования).
    Без проверки охвата — вызывается там, где доступ уже подтверждён."""
    viewer_dept = viewer_department(db, user)
    out = _request_out(req)
    out.update(annotate(db, user, req, viewer_dept))
    out["decisions"] = [DecisionOut(
        id=d.id, stage=d.stage, stage_title=Stage.TITLES.get(d.stage, d.stage),
        user_name=d.user_name, decision=d.decision,
        decision_title=Decision.TITLES.get(d.decision, d.decision),
        comment=d.comment, created_at=d.created_at,
    ) for d in req.decisions]
    out["timeline"] = _timeline(req)
    return out


@router.get("/{request_id}", response_model=RequestDetailOut)
def get_request(request_id: int, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    if not can_view(user, req, viewer_department(db, user), request_department(db, req)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Эта заявка вне вашего доступа")
    return _request_detail(db, user, req)
```

В `do_action` заменить финальную строку `return get_request(request_id, db, user)` на:

```python
    return _request_detail(db, user, req)
```

- [ ] **Step 5: Запустить — убедиться, что проходит**

Run: `& '<venv python>' test_visibility.py`
Expected: PASS — все `[OK]`, `FAIL=0`.

- [ ] **Step 6: Регрессия**

Run (по очереди): `& '<venv python>' test_ticketing.py` и `& '<venv python>' test_v40.py`
Expected: `test_ticketing` — 11 OK, 0 FAIL; `test_v40` — 21 OK, 0 FAIL. (Оба создают заявки директором и HR — их роли видят всё, поток не должен сломаться.)

- [ ] **Step 7: Коммит**

```bash
git add backend/app/schemas/schemas.py backend/app/api/requests.py backend/test_visibility.py
git commit -m "feat(visibility): охват и пометки в списке и карточке заявок"
```

---

## Task 3: Гейт охвата на под-ресурсах заявки (журналы, кнопки, файлы)

**Files:**
- Modify: `backend/app/api/requests.py` (`available_actions`, `get_audit`, `get_notifications`)
- Modify: `backend/app/api/files.py` (`list_files`, `download_file`)
- Test: `backend/test_visibility.py` (дополнить)

**Interfaces:**
- Consumes: `visibility.can_view`, `visibility.viewer_department`, `visibility.request_department`.
- Produces: под-ресурсы чужой заявки → 403 (журналы/файлы/кнопки не утекают).

- [ ] **Step 1: Написать падающий тест** — дополнить `backend/test_visibility.py` (перед блоком «Уборка»):

```python
print("\n=== Под-ресурсы чужой заявки закрыты ===")
from app.api.requests import get_audit, get_notifications, available_actions
from app.api.files import list_files
for fn_name, fn in [("журнал действий", get_audit), ("журнал писем", get_notifications),
                    ("кнопки", available_actions), ("файлы", list_files)]:
    try:
        fn(oa["id"], db, alien)
        check(f"посторонний НЕ получает {fn_name} чужой заявки", False, "не было исключения")
    except HTTPException as e:
        check(f"посторонний → 403 на {fn_name}", e.status_code == 403, e.status_code)
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `& '<venv python>' test_visibility.py`
Expected: FAIL — под-ресурсы пока не проверяют охват (исключения 403 нет).

- [ ] **Step 3: Добавить общий гейт и применить его**

В `backend/app/api/requests.py` добавить помощник (после импортов):

```python
def _require_view(db: Session, user: User, req: Request) -> None:
    """403, если заявка вне охвата вошедшего (для под-ресурсов заявки)."""
    if not can_view(user, req, viewer_department(db, user), request_department(db, req)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Эта заявка вне вашего доступа")
```

В `available_actions`, `get_audit`, `get_notifications` — сразу после получения `req = db.get(Request, request_id)` и проверки на 404 добавить:

```python
    _require_view(db, user, req)
```

Для `get_audit`/`get_notifications`, где сейчас нет объекта заявки (берутся строки по `request_id`), сначала получить заявку и проверить:

```python
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    _require_view(db, user, req)
```
(оставив существующую проверку роли «только участники согласования» ниже).

В `backend/app/api/files.py`:
- добавить импорт: `from app.services.visibility import can_view, viewer_department, request_department`
- в `list_files` и `download_file` после получения `req` (в `download_file` заменить `_get_request(db, request_id)` на присваивание `req = _get_request(db, request_id)`) добавить проверку:

```python
    if not can_view(user, req, viewer_department(db, req_user := user), request_department(db, req)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Эта заявка вне вашего доступа")
```
(упростить: без «моржового» оператора —)

```python
    if not can_view(user, req, viewer_department(db, user), request_department(db, req)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Эта заявка вне вашего доступа")
```
В `list_files` заявка сейчас берётся как `req = _get_request(db, request_id)` для роли не-employee — добавить проверку охвата там же (для роли employee функция и так возвращает `[]`).

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `& '<venv python>' test_visibility.py`
Expected: PASS — все `[OK]`, `FAIL=0`.

- [ ] **Step 5: Регрессия**

Run: `& '<venv python>' test_ticketing.py` (11 OK) — проверяет, что «свои» роли по-прежнему получают кнопки/переходы.

- [ ] **Step 6: Коммит**

```bash
git add backend/app/api/requests.py backend/app/api/files.py backend/test_visibility.py
git commit -m "feat(visibility): закрыть под-ресурсы чужой заявки (журналы, кнопки, файлы)"
```

---

## Task 4: Интерфейс — вкладки, фильтр по отделу, поиск по ФИО

**Files:**
- Modify: `frontend/src/api.ts` (интерфейс `RequestItem`)
- Modify: `frontend/src/pages/RequestsList.tsx`

**Interfaces:**
- Consumes: поля `is_mine`, `in_my_queue`, `department` из `GET /api/requests`; роль из `localStorage.user`.
- Produces: экран со вкладками по роли + фильтр/поиск.

- [ ] **Step 1: Добавить поля в тип** — `frontend/src/api.ts`, в интерфейс `RequestItem` (после `notify_overrides: ...`):

```typescript
  is_mine: boolean
  in_my_queue: boolean
  department: string | null
```

- [ ] **Step 2: Переписать `frontend/src/pages/RequestsList.tsx`**

```tsx
// Список заявок: вкладки по роли + фильтр по отделу и поиск по ФИО (модуль 2)
import { useEffect, useMemo, useState } from 'react'
import { Button, Card, Input, Select, Space, Table, Tabs, Tag, Typography } from 'antd'
import { Link, useNavigate } from 'react-router-dom'
import dayjs from 'dayjs'
import { api, type RequestItem, type User } from '../api'
import { SceneDawnOcean } from '../scenes'

const statusColor: Record<string, string> = {
  'В процессе': 'blue', 'Завершено': 'green', 'Согласование невозможно': 'red',
}

export default function RequestsList() {
  const [rows, setRows] = useState<RequestItem[]>([])
  const [loading, setLoading] = useState(true)
  const [dept, setDept] = useState<string | undefined>()
  const [query, setQuery] = useState('')
  const navigate = useNavigate()
  const me: User | null = JSON.parse(localStorage.getItem('user') ?? 'null')
  const role = me?.role
  const canCreate = role !== 'employee'
  const hasQueue = role === 'dept_head' || role === 'director'
  const hasAll = role === 'dept_head' || role === 'hr' || role === 'office_manager'
  const allTabLabel = role === 'dept_head' ? 'Заявки отдела' : 'Все заявки'

  useEffect(() => {
    api.get<RequestItem[]>('/requests').then(({ data }) => setRows(data)).finally(() => setLoading(false))
  }, [])

  // Список отделов для фильтра (из полученных заявок)
  const departments = useMemo(
    () => Array.from(new Set(rows.map((r) => r.department).filter((d): d is string => !!d))).sort(),
    [rows])

  // Заявки для вкладки «Все/Заявки отдела» с учётом фильтра и поиска
  const allFiltered = useMemo(() => rows.filter((r) =>
    (!dept || r.department === dept) &&
    (!query.trim() || r.employee_name.toLowerCase().includes(query.trim().toLowerCase()))
  ), [rows, dept, query])

  const columns = [
    { title: '№', dataIndex: 'id', width: 60 },
    { title: '№ на сайте', dataIndex: 'external_id', width: 110, render: (v: string | null) => v ?? '—' },
    { title: 'Сотрудник', dataIndex: 'employee_name',
      render: (v: string, r: RequestItem) => <Link to={`/requests/${r.id}`}>{v}</Link> },
    { title: 'Отдел', dataIndex: 'department', width: 160, render: (v: string | null) => v ?? '—' },
    { title: 'Куда', render: (_: unknown, r: RequestItem) => `${r.destination_country}, ${r.destination_city}` },
    { title: 'Даты', render: (_: unknown, r: RequestItem) =>
        `${dayjs(r.date_start).format('DD.MM.YYYY')} — ${dayjs(r.date_end).format('DD.MM.YYYY')}` },
    { title: 'Этап', dataIndex: 'stage_title' },
    { title: 'Статус', dataIndex: 'status', width: 200,
      render: (v: string, r: RequestItem) => (<>
        <Tag color={statusColor[v]}>{v}</Tag>
        {r.returned_by_director && r.status === 'В процессе' && <Tag color="orange">возвращена директором</Tag>}
      </>) },
  ]

  const renderTable = (data: RequestItem[]) => (
    <Table<RequestItem> rowKey="id" loading={loading} dataSource={data} columns={columns}
      onRow={(r) => ({ onClick: () => navigate(`/requests/${r.id}`), style: { cursor: 'pointer' } })} />
  )

  const tabs = [
    { key: 'mine', label: 'Мои заявки', children: renderTable(rows.filter((r) => r.is_mine)) },
    ...(hasQueue ? [{ key: 'queue', label: 'На согласовании у меня',
        children: renderTable(rows.filter((r) => r.in_my_queue)) }] : []),
    ...(hasAll ? [{ key: 'all', label: allTabLabel, children: (
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Space wrap>
            <Select allowClear placeholder="Отдел" style={{ minWidth: 220 }} value={dept}
              onChange={setDept} options={departments.map((d) => ({ value: d }))} />
            <Input.Search allowClear placeholder="Поиск по ФИО" style={{ width: 260 }}
              onChange={(e) => setQuery(e.target.value)} />
          </Space>
          {renderTable(allFiltered)}
        </Space>) }] : []),
  ]

  return (
    <>
      <div className="scene-bg" aria-hidden><SceneDawnOcean /></div>
      <div className="scene-fg scene-dark">
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 16 }}>
          <Typography.Title level={3} className="page-title" style={{ margin: 0 }}>
            Заявки на командировки</Typography.Title>
          {canCreate && <Button type="primary" onClick={() => navigate('/requests/new')}>Создать заявку</Button>}
        </div>
        <Card styles={{ body: { padding: tabs.length > 1 ? 16 : 0 } }}>
          {tabs.length > 1 ? <Tabs items={tabs} /> : renderTable(rows.filter((r) => r.is_mine))}
        </Card>
      </div>
    </>
  )
}
```

- [ ] **Step 3: Проверить сборку интерфейса**

Run: `Set-Location C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка без ошибок TypeScript (нет `error TSxxxx`).

- [ ] **Step 4: Коммит**

```bash
git add frontend/src/api.ts frontend/src/pages/RequestsList.tsx
git commit -m "feat(visibility): вкладки, фильтр по отделу и поиск по ФИО в списке заявок"
```

---

## Self-Review (заполнено автором плана)

**Покрытие спеки:**
- Роли/вкладки → Task 4 (вкладки по роли).
- Охват на сервере → Task 1 (`can_view`) + Task 2 (список/карточка) + Task 3 (под-ресурсы).
- Связка вход→свои/отдел → Task 1 (`is_traveler`, `viewer_department`, `request_department`).
- Пометки is_mine/in_my_queue/department → Task 1 (`annotate`) + Task 2 (схема, список).
- Фильтр по отделу + поиск по ФИО → Task 4.
- Пограничные случаи (нет отдела/почты) → покрыты логикой `can_view`/`is_traveler` (проверяется на `r_other` без employee_id).
- Тест → Task 1–3 (test_visibility.py).

**Placeholder-скан:** нет «TBD/TODO»; весь код приведён.

**Согласованность типов:** имена `viewer_department/request_department/is_traveler/in_queue/can_view/annotate/_request_detail/_require_view` одинаковы во всех задачах; поля `is_mine/in_my_queue/department` совпадают в схеме, API и `api.ts`.

**Примечание по ponytail:** `department` вычисляется через `db.get(Employee, id)` на заявку — на десятках заявок приемлемо (сессия кеширует). Если список вырастет — заменить на один `IN`-запрос. `// ponytail: пер-заявочный db.get, батч-запрос если список вырастет`.
