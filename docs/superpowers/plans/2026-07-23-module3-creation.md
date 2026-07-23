# Модуль 3 — Создание заявки (кто за кого + авто-почта): план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Все роли создают заявки (сотрудник за себя, руководитель за свой отдел, директор/HR/офис за любого); почта командируемого подтягивается автоматически (вошедший → своя; иначе AD по ФИО → запас: учётка по ФИО).

**Architecture:** Новая `ad_lookup_email` (поиск почты в AD по ФИО через сервисную учётку, за флагом) + `resolve_traveler_email` (AD → учётка → None). `create_request` определяет командируемого по роли и проставляет ФИО/почту сам. Форма создания убирает поле почты, для сотрудника блокирует ФИО.

**Tech Stack:** Python 3.12 + FastAPI + SQLAlchemy (SQLite), React + TS + Ant Design, ldap3.

## Global Constraints

- Python с зависимостями — ТОЛЬКО venv: `C:\TravelmartIntegration\backend\.venv\Scripts\python.exe`. Системный python без зависимостей не использовать.
- Запуск тестов (PowerShell): `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & '<venv python>' <файл>`. Сборка фронта: `Set-Location C:\TravelmartIntegration\frontend; npm run build`. Bash-tool ненадёжен — только PowerShell.
- Тесты — отдельные скрипты в стиле `backend/test_ticketing.py` (функция `check`, `sys.exit(1 if fail else 0)`). Не pytest.
- Комментарии/тексты — на РУССКОМ. Стиль ponytail. Новых зависимостей не добавлять (ldap3 уже есть).
- Роли (`Role`): `EMPLOYEE`, `DEPT_HEAD`, `DIRECTOR`, `HR`, `OFFICE_MANAGER`. Выполнять на ветке `feature/module3-creation`, коммиты по шагам.

---

## Task 1: Поиск почты по ФИО (AD + запас по учётке)

**Files:**
- Modify: `backend/app/core/config.py`
- Modify: `backend/app/integrations/active_directory.py`
- Modify: `backend/app/services/employees.py`
- Test: `backend/test_module3.py`

**Interfaces produced:**
- `ad_lookup_email(full_name: str) -> str | None`
- `resolve_traveler_email(db, full_name: str) -> str | None`

- [ ] **Step 1: Настройки сервисной учётки** — в `config.py`, в блоке AD (после `AD_TIMEOUT`):

```python
    # Сервисная учётка для ПОИСКА почты сотрудника по ФИО в каталоге AD (модуль 3).
    # Пусто = поиск выключен (почта берётся только из заведённых учёток). Даёт IT.
    AD_LOOKUP_USER: str = ""
    AD_LOOKUP_PASSWORD: str = ""
```

- [ ] **Step 2: Написать падающий тест** — `backend/test_module3.py`:

```python
# -*- coding: utf-8 -*-
"""Тесты модуля 3 (создание заявки: кто за кого + авто-почта). Запуск: python test_module3.py"""
import io, sys
from datetime import date, timedelta
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401
from app.models.db import SessionLocal
from app.services.employees import resolve_traveler_email

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()

print("=== resolve_traveler_email (AD выключен → запас по учётке) ===")
check("почта по ФИО из учётки (директор)",
      resolve_traveler_email(db, "Бордей Николай") == "nikolay.bordey@medfarmu.ru",
      resolve_traveler_email(db, "Бордей Николай"))
check("неизвестный ФИО → None", resolve_traveler_email(db, "Ктототут Неизвестный Иванович") is None)

db.close()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Step 3: Запустить — упадёт** (`ImportError: cannot import name 'resolve_traveler_email'`).

Run: `& '<venv python>' test_module3.py` → FAIL.

- [ ] **Step 4a: `ad_lookup_email`** — в конец `active_directory.py`:

```python
def ad_lookup_email(full_name: str) -> str | None:
    """Ищет корпоративную почту сотрудника по ФИО в каталоге AD через сервисную учётку.

    Возвращает email или None: если AD выключен, не задана сервисная учётка, сервер недоступен
    или сотрудник не найден. Ничего не выбрасывает.
    """
    if not (settings.AD_ENABLED and settings.AD_LOOKUP_USER and settings.AD_LOOKUP_PASSWORD):
        return None
    name = (full_name or "").strip()
    if not name:
        return None
    try:
        import ldap3
    except ImportError:
        return None
    try:
        server = ldap3.Server(settings.AD_SERVER, connect_timeout=settings.AD_TIMEOUT)
        conn = ldap3.Connection(server, user=settings.AD_LOOKUP_USER,
                                password=settings.AD_LOOKUP_PASSWORD,
                                authentication=ldap3.SIMPLE, receive_timeout=settings.AD_TIMEOUT)
        if not conn.bind():
            return None
        base_dn = ",".join(f"DC={p}" for p in settings.AD_DOMAIN.split(".") if p)
        # экранируем спецсимволы ФИО для LDAP-фильтра
        safe = (name.replace("\\", "\\5c").replace("(", "\\28")
                    .replace(")", "\\29").replace("*", "\\2a"))
        conn.search(base_dn, f"(&(objectClass=user)(displayName={safe}))", attributes=["mail"])
        email = str(conn.entries[0].mail or "") or None if conn.entries else None
        conn.unbind()
        return email
    except Exception:
        return None
```

- [ ] **Step 4b: `resolve_traveler_email`** — в конец `services/employees.py`:

```python
def resolve_traveler_email(db: Session, full_name: str) -> str | None:
    """Почта командируемого по ФИО: каталог AD → заведённая учётка по ФИО → None."""
    from app.integrations.active_directory import ad_lookup_email
    return ad_lookup_email(full_name) or (
        (u := find_user_by_name(db, full_name)) and u.email) or None
```

- [ ] **Step 5: Запустить — пройдёт** (`ИТОГО: OK=2, FAIL=0`).

- [ ] **Step 6: Коммит**

```bash
git add backend/app/core/config.py backend/app/integrations/active_directory.py backend/app/services/employees.py backend/test_module3.py
git commit -m "feat(module3): поиск почты командируемого по ФИО (AD + запас по учётке)"
```

---

## Task 2: create_request — командируемый по роли + авто-почта

**Files:**
- Modify: `backend/app/api/requests.py` (`limit_preview`, `create_request`)
- Test: `backend/test_module3.py` (дополнить)

**Interfaces consumed:** `resolve_traveler_email`, `viewer_department`, `find_employee`, `normalize_name`.

- [ ] **Step 1: Снять запрет роли в `limit_preview`** — удалить строки:

```python
    if user.role == Role.EMPLOYEE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Недоступно для роли «Сотрудник».")
```
(в функции `limit_preview` — сотрудник тоже может увидеть сверку лимитов для себя).

- [ ] **Step 2: Дописать падающий тест** — в `backend/test_module3.py` перед `db.close()`:

```python
print("\n=== create_request: кто за кого + авто-почта ===")
from app.api.requests import create_request
from app.schemas.schemas import RequestCreateIn
from app.models.models import User, Role, Request
from app.core.security import hash_password
from app.services.employees import find_employee, normalize_name
from fastapi import HTTPException

d1 = date.today() + timedelta(days=6); d2 = d1 + timedelta(days=2)
created = []

def _data(name):
    return RequestCreateIn(employee_name=name, payer="МФД", destination_city="Санкт-Петербург",
        date_start=d1, date_end=d2, purpose="Решение рабочих вопросов",
        trip_composition="билеты и отель", transport_type="ж/д", transport_class="купе",
        accommodation_cost=5000)

director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
hr = db.query(User).filter(User.email == "hr@medfarmu.ru").first()

# 1) Сотрудник создаёт за себя — ФИО/почта из его учётки, ввод чужого ФИО игнорируется
emp = db.query(User).filter(User.email == "test.employee@medfarmu.ru").first()
if emp is None:
    emp = User(full_name="Тестовый Сотрудник", email="test.employee@medfarmu.ru",
               role=Role.EMPLOYEE, password_hash=hash_password("x"))
    db.add(emp); db.commit(); db.refresh(emp)
out = create_request(_data("Кто-То Другой Иванович"), db, emp); created.append(out["id"])
check("сотрудник: командируемый = он сам (ФИО из учётки)", out["employee_name"] == emp.full_name, out["employee_name"])
check("сотрудник: почта = его учётки", out["employee_email"] == emp.email, out["employee_email"])

# 2) Директор создаёт за известного по учётке — почта подтянулась
out = create_request(_data("Бордей Николай"), db, director); created.append(out["id"])
check("директор за другого: почта подтянута по ФИО", out["employee_email"] == "nikolay.bordey@medfarmu.ru", out["employee_email"])

# 3) Директор за неизвестного — заявка создаётся, почта пустая
out = create_request(_data("Неизвестный Сотрудник Петрович"), db, director); created.append(out["id"])
check("директор за неизвестного: заявка создана", out["id"] is not None)
check("директор за неизвестного: почта пустая", not out["employee_email"], out["employee_email"])

# 4) Руководитель отдела: за сотрудника своего отдела — ок; за чужого — 422
head = db.query(User).filter(User.full_name == "Виноградов Алексей Евгеньевич").first()
if head is None:
    head = User(full_name="Виноградов Алексей Евгеньевич", email="vino.head@medfarmu.ru",
                role=Role.DEPT_HEAD, password_hash=hash_password("x"))
    db.add(head); db.commit(); db.refresh(head)
out = create_request(_data("Антипов Степан Александрович"), db, head); created.append(out["id"])  # тот же отдел
check("руководитель за сотрудника своего отдела — ок", out["id"] is not None)
try:
    create_request(_data("Бордей Николай"), db, head)  # чужой/другой отдел
    check("руководитель за чужого — отклонено", False, "не было исключения")
except HTTPException as e:
    check("руководитель за чужого — 422", e.status_code == 422, e.status_code)

# уборка
for _id in created:
    r = db.get(Request, _id)
    if r:
        for dec in r.decisions: db.delete(dec)
        db.delete(r)
db.commit()
```

- [ ] **Step 3: Запустить — упадёт** (сотрудник ещё заблокирован / ФИО не форсится).

- [ ] **Step 4: Реализовать `create_request`** — заменить блок от снятия запрета до создания `req`.

Удалить старый запрет роли:
```python
    if user.role == Role.EMPLOYEE:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Сотрудники создают командировки на сайте smart.travelmart.ru — "
                            "в этой программе заявки заводят участники согласования.")
```

Импорты в начале функции — добавить `normalize_name`, `resolve_traveler_email`, `viewer_department`:
```python
    from app.models.models import Employee
    from app.services.employees import (find_employee, resolve_dept_head, find_user_by_name,
                                        normalize_name, resolve_traveler_email)
    from app.services.visibility import viewer_department
    from app.services.limits import check_limits
```

После проверки дат и уникальности `external_id` вставить определение командируемого (ДО вычисления `org`):
```python
    # --- Кто командируемый и его почта (модуль 3) ---
    org = data.payer if data.payer in ("МФД", "МФО") else None
    if user.role == Role.EMPLOYEE:
        # сотрудник создаёт только за себя — ФИО и почту берём из его учётки
        traveler_name = user.full_name
        traveler_email = user.email
    else:
        traveler_name = (data.employee_name or "").strip()
        if len(traveler_name) < 3:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Укажите ФИО командируемого сотрудника.")
        if user.role == Role.DEPT_HEAD and normalize_name(traveler_name) != normalize_name(user.full_name):
            emp_chk = find_employee(db, traveler_name, org)
            my_dept = viewer_department(db, user)
            if not (emp_chk and emp_chk.department and my_dept and emp_chk.department == my_dept):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    "Руководитель может создавать заявки только за сотрудников своего отдела.")
        traveler_email = resolve_traveler_email(db, traveler_name)
```

Заменить последующее `employee = find_employee(db, data.employee_name, org)` на использование `traveler_name` (и убрать повторное определение `org`, оно уже выше):
```python
    employee = find_employee(db, traveler_name, org)
    category = employee.category if employee else Employee.CAT_STAFF
```

При создании `req` перекрыть ФИО/почту (исключить их из `model_dump`):
```python
    req = Request(
        **data.model_dump(exclude={"over_limit_comment", "employee_name", "employee_email"}),
        employee_name=traveler_name, employee_email=traveler_email,
        created_by=user.id, stage=start_stage,
        employee_id=employee.id if employee else None,
        dept_head_name=dept_head_name, dept_head_email=dept_head_email,
        over_limit_comment=over_comment, limit_result=limit_result,
    )
```

- [ ] **Step 5: Запустить — пройдёт** (`test_module3.py` без FAIL).

- [ ] **Step 6: Регрессия** — `test_v40.py` (21 OK), `test_ticketing.py` (11 OK), `test_visibility.py` (27 OK).

- [ ] **Step 7: Коммит**

```bash
git add backend/app/api/requests.py backend/test_module3.py
git commit -m "feat(module3): создание заявки любой ролью, командируемый и почта по роли"
```

---

## Task 3: Форма создания — только ФИО, кнопка «Создать» всем

**Files:**
- Modify: `frontend/src/pages/RequestNew.tsx`
- Modify: `frontend/src/pages/RequestsList.tsx`

- [ ] **Step 1: `RequestsList.tsx`** — показать кнопку создания всем ролям. Заменить:
```tsx
  const canCreate = role !== 'employee'
```
на:
```tsx
  const canCreate = true  // модуль 3: создают все роли (сотрудник — за себя)
```

- [ ] **Step 2: `RequestNew.tsx`** — убрать поле почты; для сотрудника подставить и заблокировать ФИО.

(a) В `interface FormValues` удалить строку `employee_email?: string`.

(b) Считать роль/имя вошедшего (после `const { message } = AntdApp.useApp()`):
```tsx
  const me = JSON.parse(localStorage.getItem('user') ?? 'null') as { role?: string; full_name?: string } | null
  const isEmployee = me?.role === 'employee'
```

(c) В `<Form ... initialValues={...}>` добавить подстановку ФИО сотрудника:
```tsx
initialValues={{ destination_country: 'Россия', trip_composition: 'билеты и отель',
                 ...(isEmployee ? { employee_name: me?.full_name } : {}) }}
```

(d) Поле ФИО — для сотрудника заблокировать; убрать поле почты. Заменить весь `<Row gutter={16}>` с ФИО/почтой/телефоном на:
```tsx
        <Row gutter={16}>
          <Col span={12}>
            <Form.Item name="employee_name" label="ФИО командируемого сотрудника"
              rules={[{ required: true, min: 3, message: 'Укажите ФИО' }]}
              tooltip={isEmployee ? 'Заявка создаётся на вас' : 'Почта подтянется автоматически по ФИО'}>
              <Input placeholder="Антипов Степан Александрович" disabled={isEmployee} />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="employee_phone" label="Телефон">
              <Input placeholder="+7..." />
            </Form.Item>
          </Col>
        </Row>
```

(e) В `onFinish` убрать `employee_email` из payload. Заменить формирование payload:
```tsx
    const payload: Record<string, unknown> = {
      ...v,
      dates: undefined,
      date_start: v.dates[0].format('YYYY-MM-DD'),
      date_end: v.dates[1].format('YYYY-MM-DD'),
    }
```
(строку `employee_email: v.employee_email?.trim() || undefined,` удалить).

- [ ] **Step 3: Сборка** — `npm run build` без ошибок TypeScript.

- [ ] **Step 4: Коммит**

```bash
git add frontend/src/pages/RequestNew.tsx frontend/src/pages/RequestsList.tsx
git commit -m "feat(module3): форма создания — только ФИО, почта авто, создание доступно всем ролям"
```

---

## Self-Review
- Кто за кого → Task 2 (проверка роли). Авто-почта → Task 1 (`resolve_traveler_email`) + Task 2 (проставление). Форма/кнопка → Task 3.
- Плейсхолдеров нет; имена `ad_lookup_email`/`resolve_traveler_email`/`viewer_department` согласованы между задачами.
- Пограничные: почта None (Task 2 тест «директор за неизвестного»), руководитель за чужого (422), сотрудник форсится на себя.
- Зависимость AD (поиск по ФИО) — за флагом, тесты идут по запасу (учётка по ФИО), AD не требуется для прогона.
