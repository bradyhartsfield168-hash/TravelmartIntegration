# Справочник с двумя вкладками и редактируемые лимиты — план работ

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** перенести нормы командировочных расходов из кода в базу и дать директору, администраторам и названным в настройке людям экран, где эти нормы видно и можно поправить.

**Architecture:** нормы переезжают в таблицу `limit_rules` (три категории; генеральный директор не проверяется, строки у него нет) и суточные — в таблицу `settings`. Обе заполняются при первом старте нынешними значениями из кода, поэтому поведение не меняется. `services/limits.py` перестаёт хранить нормы и начинает их читать, получая сессию базы первым аргументом; три места вызова правятся под новую подпись. Новый `api/limits.py` отдаёт и принимает всю вкладку целиком, право проверяется на сервере. Экран `/employees` получает две вкладки.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2 (`Mapped`/`mapped_column`), SQLite, pydantic v2; React 19 + TypeScript + Ant Design 6, react-router-dom 7.

**Спека:** `docs/superpowers/specs/2026-08-03-limits-editing-design.md`.

## Global Constraints

- Комментарии в коде и тексты интерфейса — **на русском**.
- Тесты — **отдельные скрипты со счётчиком OK/FAIL, не pytest**. Новый скрипт: `backend/test_limits_edit.py`.
- Запуск тестов (обязателен `PYTHONIOENCODING=utf-8`, иначе падает на символе `→`):
  ```powershell
  Set-Location C:\TravelmartIntegration\backend
  $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
  & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_limits_edit.py
  ```
- Правка интерфейса не видна, пока не выполнен `cd frontend; npm run build` — сервер отдаёт собранную папку `frontend/dist`, а не исходники.
- Перезапуск портала делает только владелец. Для своих проверок поднимать сервер на свободном порту (8123/8124).
- Категории лимитов: `management_head`, `lead_manager`, `staff` — редактируемые; `gendir` — не проверяется, строки в базе нет.
- Нынешние значения, которые должны сохраниться после переезда: management_head — эконом/св/10000/8000/13200; lead_manager — эконом/св/10000/8000/11000; staff — эконом/купе/7600/6100/нет; суточные 700.
- Ветка работы: `feature/limits-editing` от текущей `feature/ad-sso`.
- Коммит на задачу, тексты коммитов на русском.

---

### Task 0: Ветка

- [ ] **Шаг 1: создать ветку**

```bash
cd /c/TravelmartIntegration
git checkout -b feature/limits-editing
```

- [ ] **Шаг 2: убедиться, что все тринадцать тестов зелёные ДО начала**

Прогнать хотя бы те, которых работа коснётся:

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
& '.\.venv\Scripts\python.exe' test_v40.py
& '.\.venv\Scripts\python.exe' test_booking_fact.py
```

Ожидается: у обоих в конце `FAIL: 0`. Если что-то уже красное — остановиться и разобраться, иначе потом не отличить своё от чужого.

---

### Task 1: Таблицы норм и заполнение при первом старте

**Files:**
- Modify: `backend/app/models/models.py` (в конец файла)
- Modify: `backend/app/services/limits.py` (значения по умолчанию)
- Modify: `backend/app/services/seed.py` (заполнение)
- Modify: `backend/app/main.py:58-60` (вызов заполнения)
- Test: `backend/test_limits_edit.py` (создать)

**Interfaces:**
- Produces: `models.LimitRule` (поля `category, air_max, rail_max, hotel_msk, hotel_region, spb_rail, updated_at, updated_by`), `models.Setting` (`key, value, updated_at, updated_by`), `models.PER_DIEM_KEY = "per_diem_rf"`, `limits.DEFAULT_RULES`, `limits.DEFAULT_PER_DIEM`, `seed.seed_limits(db)`.

- [ ] **Шаг 1: написать падающий тест**

Создать `backend/test_limits_edit.py`:

```python
# -*- coding: utf-8 -*-
"""Тесты редактируемых лимитов: заполнение при старте, чтение из базы, право правки,
эндпоинты, журнал. Запуск: python test_limits_edit.py"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  — поднимает базу и заполняет справочники
from app.models.db import SessionLocal
from app.models.models import LimitRule, Setting, PER_DIEM_KEY, Employee
from app.services.seed import seed_limits

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()

print("\n--- 1. Заполнение норм при первом старте ---")
mgmt = db.get(LimitRule, Employee.CAT_MANAGEMENT)
lead = db.get(LimitRule, Employee.CAT_LEAD)
staff = db.get(LimitRule, Employee.CAT_STAFF)
check("строка «Руководство Общества» создана", mgmt is not None)
check("строка «Ведущий менеджер» создана", lead is not None)
check("строка «Старший менеджер / прочие» создана", staff is not None)
check("генерального директора в таблице нет",
      db.get(LimitRule, Employee.CAT_GENDIR) is None)
check("нормы руководства = прежние из кода",
      mgmt and (mgmt.air_max, mgmt.rail_max, mgmt.hotel_msk, mgmt.hotel_region, mgmt.spb_rail)
      == ("эконом", "св", 10000, 8000, 13200),
      extra=str(mgmt and (mgmt.air_max, mgmt.rail_max, mgmt.hotel_msk, mgmt.hotel_region, mgmt.spb_rail)))
check("нормы ведущего менеджера = прежние из кода",
      lead and lead.spb_rail == 11000 and lead.hotel_msk == 10000)
check("у «прочих» потолка ж/д МСК↔СПб нет (пусто)",
      staff and staff.spb_rail is None and staff.rail_max == "купе" and staff.hotel_region == 6100)
per = db.get(Setting, PER_DIEM_KEY)
check("суточные заведены и равны 700", per is not None and per.value == "700",
      extra=str(per and per.value))

print("\n--- 2. Повторное заполнение не затирает правки ---")
staff.hotel_region = 9999
db.commit()
seed_limits(db)
db.refresh(staff)
check("правку не затёрло", staff.hotel_region == 9999, extra=str(staff.hotel_region))
staff.hotel_region = 6100  # вернули как было
db.commit()

print(f"\nИТОГО: OK: {ok}, FAIL: {fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
& '.\.venv\Scripts\python.exe' test_limits_edit.py
```

Ожидается: `ImportError: cannot import name 'LimitRule' from 'app.models.models'`.

- [ ] **Шаг 3: добавить таблицы**

В конец `backend/app/models/models.py`:

```python
class LimitRule(Base):
    """Нормы командировочных расходов по категории сотрудника.

    Строки генерального директора здесь НЕТ намеренно: его командировки не проверяются,
    проверять нечего. Пустой spb_rail = потолка стоимости ж/д МСК↔СПб нет.
    """
    __tablename__ = "limit_rules"

    category: Mapped[str] = mapped_column(String(30), primary_key=True)
    air_max: Mapped[str] = mapped_column(String(30))          # потолок класса авиабилета
    rail_max: Mapped[str] = mapped_column(String(30))         # потолок класса ж/д
    hotel_msk: Mapped[int] = mapped_column(Integer)           # проживание в Москве, ₽/сутки
    hotel_region: Mapped[int] = mapped_column(Integer)        # проживание в регионах, ₽/сутки
    spb_rail: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


class Setting(Base):
    """Простые значения «ключ → значение». Сегодня одно: суточные по РФ.

    Суточные не зависят от категории сотрудника, поэтому в таблице норм им не место.
    """
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


PER_DIEM_KEY = "per_diem_rf"   # ключ суточных в таблице settings
```

- [ ] **Шаг 4: перенести значения по умолчанию в `limits.py`**

В `backend/app/services/limits.py` **заменить** словарь `LIMITS` (строки 40–55) на:

```python
# Нормы «как было в коде» — ими таблица заполняется при первом старте (services/seed.py)
# и они же служат запасом, если значение в базе испорчено. Генерального директора здесь
# нет: его командировки не проверяются.
DEFAULT_RULES = {
    Employee.CAT_MANAGEMENT: {
        "air_max": "эконом", "rail_max": "св",
        "hotel_msk": 10000, "hotel_region": 8000, "spb_rail": 13200,
    },
    Employee.CAT_LEAD: {
        "air_max": "эконом", "rail_max": "св",
        "hotel_msk": 10000, "hotel_region": 8000, "spb_rail": 11000,
    },
    Employee.CAT_STAFF: {
        "air_max": "эконом", "rail_max": "купе",
        "hotel_msk": 7600, "hotel_region": 6100, "spb_rail": None,
    },
}
DEFAULT_PER_DIEM = 700   # суточные по РФ; заграница (2500 ₽) отложена — нет образца билета
```

Всё остальное в файле пока не трогаем — `check_limits` переводим на базу в Task 2.
Чтобы файл остался рабочим до Task 2, сразу под `DEFAULT_RULES` добавить временную строку:

```python
LIMITS = {Employee.CAT_GENDIR: None, **{
    k: {"air_max": v["air_max"], "rail_max": v["rail_max"],
        "hotel": {"msk": v["hotel_msk"], "region": v["hotel_region"]},
        "spb_rail": v["spb_rail"]} for k, v in DEFAULT_RULES.items()}}
```

(в Task 2 она удаляется вместе с чтением из словаря).

- [ ] **Шаг 5: заполнение при старте**

В `backend/app/services/seed.py` — импорты дополнить и добавить функцию в конец файла:

```python
from app.models.models import User, Role, LimitRule, Setting, PER_DIEM_KEY
from app.services.limits import DEFAULT_RULES, DEFAULT_PER_DIEM


def seed_limits(db: Session) -> None:
    """Заполняет нормы и суточные, если их ещё нет.

    Существующие строки НЕ трогаем: иначе каждый перезапуск портала затирал бы
    правки, сделанные через экран.
    """
    for category, norms in DEFAULT_RULES.items():
        if db.get(LimitRule, category) is None:
            db.add(LimitRule(category=category, **norms))
    if db.get(Setting, PER_DIEM_KEY) is None:
        db.add(Setting(key=PER_DIEM_KEY, value=str(DEFAULT_PER_DIEM)))
    db.commit()
```

В `backend/app/main.py` заменить блок строк 56–60 на:

```python
from app.services.seed import seed_users, seed_employees, seed_limits  # noqa: E402

with SessionLocal() as _db:
    seed_users(_db)
    seed_employees(_db)  # справочник сотрудников из выгрузок 1С (если пуст)
    seed_limits(_db)     # нормы командировочных расходов (если пусты)
```

Мини-миграция не нужна: таблицы новые, их создаёт `Base.metadata.create_all`.

- [ ] **Шаг 6: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_limits_edit.py
```

Ожидается: `ИТОГО: OK: 10, FAIL: 0`.

- [ ] **Шаг 7: коммит**

```bash
git add backend/app/models/models.py backend/app/services/limits.py backend/app/services/seed.py backend/app/main.py backend/test_limits_edit.py
git commit -m "feat(лимиты): нормы и суточные переезжают в базу, заполняются при первом старте"
```

---

### Task 2: `check_limits` читает нормы из базы

**Files:**
- Modify: `backend/app/services/limits.py`
- Modify: `backend/app/api/requests.py:121-124`, `backend/app/api/requests.py:191-198`
- Modify: `backend/app/services/booking_fact.py:90-99`
- Test: `backend/test_limits_edit.py` (дописать блок 3)

**Interfaces:**
- Consumes: `models.LimitRule`, `models.Setting`, `models.PER_DIEM_KEY`, `limits.DEFAULT_RULES`, `limits.DEFAULT_PER_DIEM` (Task 1).
- Produces: `limits.load_rules(db) -> dict`, `limits.per_diem(db) -> int`, новая подпись `limits.check_limits(db, *, category, destination_city, origin_city="Москва", transport_type=None, transport_class=None, transport_cost=None, accommodation_cost=None) -> dict`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_limits_edit.py` перед строкой `print(f"\nИТОГО...")`:

```python
print("\n--- 3. check_limits берёт нормы из базы ---")
from app.services.limits import check_limits, per_diem

def _check(category=Employee.CAT_STAFF, city="Казань", cost=7000):
    return check_limits(db, category=category, destination_city=city,
                        transport_type="ж/д", transport_class="купе",
                        accommodation_cost=cost)

check("проживание 7000 в регионе при норме 6100 — превышение",
      _check()["overall"] == "exceeded", extra=_check()["overall"])
staff.hotel_region = 12000
db.commit()
check("подняли норму до 12000 — стало в пределах",
      _check()["overall"] == "within", extra=_check()["overall"])
staff.hotel_region = 6100
db.commit()

check("генеральный директор по-прежнему не проверяется",
      _check(category=Employee.CAT_GENDIR)["overall"] == "not_checked")

# Пропавшая строка норм не должна означать «лимитов нет»
db.delete(staff); db.commit()
res = _check()
check("нет строки норм → «недостаточно данных», а не «не проверяется»",
      res["overall"] == "insufficient", extra=res["overall"])
seed_limits(db)                      # вернули строку на место
staff = db.get(LimitRule, Employee.CAT_STAFF)

print("\n--- 4. Суточные читаются из базы ---")
check("суточные из базы = 700", per_diem(db) == 700, extra=str(per_diem(db)))
line = [ln for ln in _check()["lines"] if ln["item"] == "Суточные"][0]
check("строка «Суточные» показывает значение из базы", line["value"] == "700 ₽",
      extra=line["value"])
per = db.get(Setting, PER_DIEM_KEY); per.value = "750"; db.commit()
check("после изменения на 750 — читается 750", per_diem(db) == 750)
per.value = "700"; db.commit()
per_bad = db.get(Setting, PER_DIEM_KEY); per_bad.value = "семьсот"; db.commit()
check("испорченное значение не роняет портал, берётся запас 700", per_diem(db) == 700)
per_bad.value = "700"; db.commit()
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
& '.\.venv\Scripts\python.exe' test_limits_edit.py
```

Ожидается: `ImportError: cannot import name 'per_diem'` (либо `TypeError` на лишнем позиционном `db`).

- [ ] **Шаг 3: переписать `limits.py` на чтение из базы**

Импорты в начале `backend/app/services/limits.py`:

```python
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import Employee, LimitRule, Setting, PER_DIEM_KEY
```

Удалить временный словарь `LIMITS` из Task 1 и добавить вместо него:

```python
def load_rules(db: Session) -> dict[str, dict]:
    """Нормы из базы в том виде, в каком их ждёт check_limits."""
    rows = db.scalars(select(LimitRule)).all()
    return {r.category: {"air_max": r.air_max, "rail_max": r.rail_max,
                         "hotel": {"msk": r.hotel_msk, "region": r.hotel_region},
                         "spb_rail": r.spb_rail}
            for r in rows}


def per_diem(db: Session) -> int:
    """Суточные по РФ. Значение хранится строкой — если оно испорчено, берём запас
    из кода: сорванная генерация «Титула» хуже, чем устаревшая цифра в нём."""
    row = db.get(Setting, PER_DIEM_KEY)
    try:
        return int(row.value) if row else DEFAULT_PER_DIEM
    except (TypeError, ValueError):
        log.warning("Суточные в базе испорчены (%r) — взят запас %s", row.value, DEFAULT_PER_DIEM)
        return DEFAULT_PER_DIEM
```

Подпись и начало `check_limits`:

```python
def check_limits(db: Session, *, category: str, destination_city: str,
                 origin_city: str = "Москва",
                 transport_type: str | None = None,
                 transport_class: str | None = None,
                 transport_cost: float | None = None,
                 accommodation_cost: float | None = None) -> dict:
```

Блок выбора норм (заменяет `norms = LIMITS.get(category)` и проверку `if norms is None`):

```python
    if category == Employee.CAT_GENDIR:   # ген. директор — не проверяется
        result["overall"] = "not_checked"
        result["lines"].append({
            "item": "Проверка лимитов", "value": "—", "limit": "по факту",
            "status": "ok", "note": "Командировки генерального директора не проверяются."})
        return result

    norms = load_rules(db).get(category)
    if norms is None:
        # Пропавшая строка норм — это НЕ «лимитов нет». Раньше и директор, и незнакомая
        # категория давали один ответ «не проверяется», то есть опечатка молча снимала
        # проверку. Теперь отдаём проверку человеку.
        log.warning("В справочнике нет норм для категории %r — проверка отдана человеку", category)
        result["overall"] = "insufficient"
        result["lines"].append({
            "item": "Проверка лимитов", "value": "—", "limit": "—", "status": "unknown",
            "note": f"В справочнике нет норм для категории «{result['category_title']}» — "
                    "проверьте вручную и сообщите администратору портала."})
        return result
```

Строку «Суточные» (была `"value": "700 ₽"`) заменить на:

```python
    allowance = per_diem(db)
    lines.append({"item": "Суточные", "value": f"{allowance} ₽", "limit": f"{allowance} ₽",
                  "status": "ok", "note": "Фиксированная норма (РФ)."})
```

- [ ] **Шаг 4: поправить три места вызова**

`backend/app/api/requests.py` (окно сверки, ~строка 121):

```python
    result = check_limits(
        db, category=category, destination_city=data.destination_city,
        transport_type=data.transport_type, transport_class=data.transport_class,
        transport_cost=data.transport_cost, accommodation_cost=data.accommodation_cost)
```

`backend/app/api/requests.py` (создание заявки, ~строка 191):

```python
    limit_result = check_limits(
        db,
        category=category,
        destination_city=data.destination_city,
        transport_type=data.transport_type,
        transport_class=data.transport_class,
        transport_cost=data.transport_cost,
        accommodation_cost=data.accommodation_cost,
    )
```

`backend/app/services/booking_fact.py` (~строка 90) — добавить `db,` первым аргументом:

```python
    result = check_limits(
        db,
        category=category,
        destination_city=fact.destination_city or req.destination_city,
        transport_type=fact.transport_type or req.transport_type,
        transport_class=fact.transport_class or req.transport_class,
        transport_cost=(fact.transport_cost if fact.transport_cost is not None
                        else req.transport_cost),
        accommodation_cost=(fact.accommodation_cost if fact.accommodation_cost is not None
                            else req.accommodation_cost),
    )
```

Проверить, что других вызовов не осталось:

```powershell
Select-String -Path C:\TravelmartIntegration\backend\app\*\*.py -Pattern "check_limits\("
```

Ожидается ровно четыре совпадения: определение в `limits.py` и три вызова выше.

- [ ] **Шаг 5: тесты должны пройти — и новые, и старые**

```powershell
& '.\.venv\Scripts\python.exe' test_limits_edit.py
& '.\.venv\Scripts\python.exe' test_v40.py
& '.\.venv\Scripts\python.exe' test_booking_fact.py
```

Ожидается: у всех трёх `FAIL: 0`. `test_v40.py` и `test_booking_fact.py` — и есть доказательство, что переезд норм в базу ничего не сломал.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/services/limits.py backend/app/api/requests.py backend/app/services/booking_fact.py backend/test_limits_edit.py
git commit -m "feat(лимиты): проверка читает нормы из базы; пропавшая строка норм больше не отменяет проверку"
```

---

### Task 3: Суточные в «Титул» — из базы

**Files:**
- Modify: `backend/app/services/excel_service.py:35`, `:57`, `:86`, `:100-105`
- Test: `backend/test_limits_edit.py` (дописать блок 5)

**Interfaces:**
- Consumes: `limits.per_diem(db)` (Task 2).
- Produces: новая подпись `excel_service.generate_reports(req, trip, trip_type, purpose, out_dir, allowance: int) -> list[tuple[str, Path]]`. `store_titul(db, req, trip, trip_type, purpose)` не меняется — суточные она читает сама.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_limits_edit.py`:

```python
print("\n--- 5. Суточные попадают в «Титул» из базы ---")
import openpyxl
from datetime import date, timedelta
from app.models.models import Request, Stage, User, Role
from app.schemas.schemas import RequestCreateIn
from app.api.requests import create_request
from app.services.excel_service import store_titul
from app.services.pdf_service import TripDates

director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
d1 = date.today() + timedelta(days=9); d2 = d1 + timedelta(days=2)
out = create_request(RequestCreateIn(
    employee_name="Виноградов Алексей Евгеньевич", payer="МФД",
    destination_city="Казань", date_start=d1, date_end=d2,
    purpose="Решение рабочих вопросов", trip_composition="только билеты",
    transport_type="ж/д", transport_class="купе", transport_cost=5000), db, director)
req = db.get(Request, out["id"])
trip = TripDates(date_departure=d1, date_arrival=d2, destination_city="Казань",
                 passenger="Виноградов Алексей Евгеньевич", outbound_is_first=True)
# days — вычисляемое свойство TripDates, в конструктор не передаётся

per = db.get(Setting, PER_DIEM_KEY); per.value = "750"; db.commit()
path = store_titul(db, req, trip, "МФД", "Решение рабочих вопросов"); db.commit()
value = openpyxl.load_workbook(path)["МФД"]["F4"].value
check("в «Титуле» суточные из базы (750)", value == 750, extra=str(value))
per.value = "700"; db.commit()
path = store_titul(db, req, trip, "МФД", "Решение рабочих вопросов"); db.commit()
value = openpyxl.load_workbook(path)["МФД"]["F4"].value
check("вернули 700 — в «Титуле» 700", value == 700, extra=str(value))

# уборка: файлы заявки и её записи, иначе SQLite выдаст этот номер новой заявке,
# и «Титул» от теста прицепится к чужой заявке (так уже ловили в test_visibility)
from app.models.models import FileRecord, Decision, AuditLog, Notification
from pathlib import Path as _P
for rec in db.query(FileRecord).filter(FileRecord.request_id == req.id).all():
    _P(rec.path).unlink(missing_ok=True); db.delete(rec)
for model in (Decision, AuditLog, Notification):
    db.query(model).filter(model.request_id == req.id).delete()
db.delete(req); db.commit()
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
& '.\.venv\Scripts\python.exe' test_limits_edit.py
```

Ожидается: `[FAIL] в «Титуле» суточные из базы (750) 700` — файл берёт константу.

- [ ] **Шаг 3: убрать константу**

В `backend/app/services/excel_service.py`:

Удалить строку 35 (`DAILY_ALLOWANCE_RF = 700  # ...`).

Подпись `generate_reports` (строка 57):

```python
def generate_reports(req, trip: TripDates, trip_type: str, purpose: str,
                     out_dir: Path, allowance: int) -> list[tuple[str, Path]]:
```

Строка 86:

```python
    ws[f"F{row}"] = allowance
```

В `store_titul` (строка ~103) заменить вызов:

```python
    from app.services.limits import per_diem
    generated = generate_reports(req, trip, trip_type, purpose, out_dir, per_diem(db))
```

В шапке-описании файла (строка 7) поправить текст: «суточные: берутся из справочника лимитов (по умолчанию 700 ₽ по РФ); заграница отложена до образца билета».

- [ ] **Шаг 4: тесты должны пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_limits_edit.py
& '.\.venv\Scripts\python.exe' test_finalize.py
```

Ожидается: `FAIL: 0` у обоих.

- [ ] **Шаг 5: коммит**

```bash
git add backend/app/services/excel_service.py backend/test_limits_edit.py
git commit -m "feat(лимиты): «Титул» берёт суточные из справочника, а не из второй копии числа в коде"
```

---

### Task 4: Кто вправе править

**Files:**
- Modify: `backend/app/core/config.py` (рядом с `PORTAL_URL`, ~строка 141)
- Modify: `backend/.env.example`
- Modify: `backend/app/services/limits.py` (функция `can_edit_limits`)
- Test: `backend/test_limits_edit.py` (дописать блок 6)

**Interfaces:**
- Produces: `settings.LIMITS_EDITORS: str`, `limits.can_edit_limits(user: User) -> bool`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_limits_edit.py`:

```python
print("\n--- 6. Право правки лимитов ---")
from app.core.config import settings as cfg
from app.services.limits import can_edit_limits

hr_user = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
check("генеральный директор правит", can_edit_limits(director) is True)
check("HR не правит", can_edit_limits(hr_user) is False)

admin_user = db.query(User).filter(User.role == Role.ADMIN).first()
check("администратор правит", can_edit_limits(admin_user) is True)

cfg.LIMITS_EDITORS = "  HR@Medfarmu.RU , someone@medfarmu.ru "
check("почта из настройки правит (регистр и пробелы не мешают)",
      can_edit_limits(hr_user) is True)
cfg.LIMITS_EDITORS = ""
check("настройку очистили — право пропало", can_edit_limits(hr_user) is False)
```

- [ ] **Шаг 2: убедиться, что тест падает**

Ожидается: `ImportError: cannot import name 'can_edit_limits'`.

- [ ] **Шаг 3: добавить настройку**

В `backend/app/core/config.py`, сразу после `PORTAL_URL` (перед `model_config`):

```python
    # --- Кто, кроме генерального директора и администраторов, вправе править лимиты ---
    # Почты через запятую. Отдельную роль для этого не заводим: роль в портале одна,
    # и выдав её Кабановой, мы отняли бы у неё право согласовывать за свой отдел.
    LIMITS_EDITORS: str = ""
```

В `backend/.env.example` добавить в конец:

```
# Кому, кроме директора и администраторов, разрешено править лимиты (почты через запятую)
LIMITS_EDITORS=
```

- [ ] **Шаг 4: добавить проверку права**

В конец `backend/app/services/limits.py`:

```python
def can_edit_limits(user) -> bool:
    """Кто вправе менять нормы: генеральный директор, администратор портала и те,
    кого владелец назвал в настройке LIMITS_EDITORS (сегодня — административный отдел).

    Проверка живёт на сервере. Признак, который эндпоинт отдаёт браузеру, — удобство,
    чтобы не рисовать активные поля зря, а не защита.
    """
    from app.core.config import settings, split_list
    from app.models.models import Role

    if user is None:
        return False
    if user.role in (Role.DIRECTOR, Role.ADMIN):
        return True
    allowed = {e.lower() for e in split_list(settings.LIMITS_EDITORS)}
    return (user.email or "").strip().lower() in allowed
```

- [ ] **Шаг 5: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_limits_edit.py
```

Ожидается: `FAIL: 0`.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/core/config.py backend/.env.example backend/app/services/limits.py backend/test_limits_edit.py
git commit -m "feat(лимиты): право правки — директор, администраторы и почты из настройки LIMITS_EDITORS"
```

---

### Task 5: Эндпоинты чтения и сохранения

**Files:**
- Create: `backend/app/api/limits.py`
- Modify: `backend/app/schemas/schemas.py` (в конец)
- Modify: `backend/app/main.py:11`, `:83` (подключение роутера)
- Test: `backend/test_limits_edit.py` (дописать блок 7)

**Interfaces:**
- Consumes: `limits.can_edit_limits`, `limits.load_rules`, `limits.per_diem`, `limits.AIR_RANK`, `limits.RAIL_RANK`, `limits.DEFAULT_PER_DIEM`, `models.LimitRule`, `models.Setting`, `models.PER_DIEM_KEY`, `audit.log_action`.
- Produces: `GET /api/limits`, `PUT /api/limits`; схемы `LimitRuleIn`, `LimitsIn`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_limits_edit.py`:

```python
print("\n--- 7. Эндпоинты чтения и сохранения ---")
from fastapi import HTTPException
from app.api.limits import get_limits, save_limits
from app.schemas.schemas import LimitsIn, LimitRuleIn
from app.models.models import AuditLog

def _payload(**over):
    rules = []
    for cat in (Employee.CAT_MANAGEMENT, Employee.CAT_LEAD, Employee.CAT_STAFF):
        r = db.get(LimitRule, cat)
        rules.append(LimitRuleIn(category=cat, air_max=r.air_max, rail_max=r.rail_max,
                                 hotel_msk=r.hotel_msk, hotel_region=r.hotel_region,
                                 spb_rail=r.spb_rail))
    data = LimitsIn(per_diem=700, rules=rules)
    for key, value in over.items():
        if key == "per_diem": data.per_diem = value
        else: setattr(data.rules[2], key, value)   # третья строка — staff
    return data

def _fails(fn, code):
    try:
        fn(); return False
    except HTTPException as exc:
        return exc.status_code == code

view = get_limits(db, director)
check("чтение отдаёт четыре строки (с генеральным директором)", len(view["rules"]) == 4,
      extra=str(len(view["rules"])))
check("первая строка — генеральный директор, не редактируется",
      view["rules"][0]["category"] == Employee.CAT_GENDIR and view["rules"][0]["checked"] is False)
check("директору отдан признак «можно править»", view["editable"] is True)
check("HR отдан признак «нельзя править»", get_limits(db, hr_user)["editable"] is False)
check("списки классов пришли", "эконом" in view["air_classes"] and "купе" in view["rail_classes"])

check("без права — 403", _fails(lambda: save_limits(_payload(), db, hr_user), 403))
check("неизвестный класс — 422",
      _fails(lambda: save_limits(_payload(rail_max="Эконом+"), db, director), 422))
# Отрицательную сумму отсекает схема при разборе тела запроса. Проверяем это ЧЕСТНО —
# через разбор словаря, а не через готовый объект: у pydantic v2 присваивание полю
# уже созданной модели по умолчанию не проверяется, и «проверка» вышла бы фиктивной.
from pydantic import ValidationError
def _bad_body():
    body = _payload().model_dump()
    body["rules"][2]["hotel_region"] = -1
    LimitsIn.model_validate(body)
try:
    _bad_body(); passed = False
except ValidationError:
    passed = True
check("отрицательная сумма отклонена схемой", passed)
check("после отказов в базе ничего не изменилось",
      db.get(LimitRule, Employee.CAT_STAFF).rail_max == "купе")

before = db.query(AuditLog).count()
save_limits(_payload(hotel_region=9000, per_diem=750), db, director); db.commit()
check("сохранение применилось", db.get(LimitRule, Employee.CAT_STAFF).hotel_region == 9000)
check("суточные сохранились", per_diem(db) == 750)
check("кто и когда — записано", db.get(LimitRule, Employee.CAT_STAFF).updated_by == director.full_name)
rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(5).all()
check("в журнале видно, что было и что стало",
      any("6 100" in (r.details or "") and "9 000" in (r.details or "") for r in rows),
      extra=str([r.details for r in rows]))

after = db.query(AuditLog).count()
save_limits(_payload(hotel_region=9000, per_diem=750), db, director); db.commit()
check("повторное сохранение без изменений журнал не засоряет",
      db.query(AuditLog).count() == after)

# вернули как было
save_limits(_payload(hotel_region=6100, per_diem=700), db, director); db.commit()
check("вернули прежние значения", db.get(LimitRule, Employee.CAT_STAFF).hotel_region == 6100)
```

- [ ] **Шаг 2: убедиться, что тест падает**

Ожидается: `ModuleNotFoundError: No module named 'app.api.limits'`.

- [ ] **Шаг 3: схемы запроса**

В конец `backend/app/schemas/schemas.py`:

```python
class LimitRuleIn(BaseModel):
    """Строка норм по категории (то, что пришло с экрана «Лимиты»)."""
    category: str
    air_max: str
    rail_max: str
    hotel_msk: int = Field(ge=0, le=1_000_000)
    hotel_region: int = Field(ge=0, le=1_000_000)
    spb_rail: int | None = Field(default=None, ge=0, le=1_000_000)


class LimitsIn(BaseModel):
    """Вкладка «Лимиты» целиком: кнопка «Сохранить» одна, значит и запрос один."""
    per_diem: int = Field(ge=0, le=100_000)
    rules: list[LimitRuleIn]
```

Допустимость самих слов классов проверяет эндпоинт: списки живут в `services/limits.py`, и тянуть сервис в схемы ради этого не надо.

- [ ] **Шаг 4: эндпоинты**

Создать `backend/app/api/limits.py`:

```python
"""Нормы командировочных расходов: показать и сохранить (вкладка «Справочник → Лимиты»).

Читать может любой вошедший: те же суммы портал и так показывает каждому сотруднику
в окне сверки лимитов при создании заявки. Править — только тем, кого пускает
can_edit_limits (проверка на сервере, а не в браузере).
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import Employee, LimitRule, Setting, PER_DIEM_KEY, User
from app.schemas.schemas import LimitsIn
from app.services.audit import log_action
from app.services.limits import (AIR_RANK, RAIL_RANK, DEFAULT_PER_DIEM,
                                 can_edit_limits, per_diem)

router = APIRouter(prefix="/api/limits", tags=["Лимиты"])

# Категории, которые вообще можно править. Генерального директора здесь нет:
# его командировки не проверяются, и строки в базе у него не заводится.
EDITABLE_CATEGORIES = (Employee.CAT_MANAGEMENT, Employee.CAT_LEAD, Employee.CAT_STAFF)

# Человеческие названия полей — для записей в журнал
FIELD_TITLES = {
    "air_max": "класс авиабилета", "rail_max": "класс ж/д",
    "hotel_msk": "проживание Москва", "hotel_region": "проживание регионы",
    "spb_rail": "потолок ж/д Москва↔Петербург",
}


def _money(value) -> str:
    """1400 → «1 400», пусто → «не проверяется» (так это и подписано на экране)."""
    if value is None:
        return "не проверяется"
    return f"{value:,.0f}".replace(",", " ")


@router.get("")
def get_limits(db: Session = Depends(get_db),
               user: User = Depends(get_current_user)) -> dict:
    """Нормы для экрана. Строк четыре: генеральный директор идёт первой, справочно."""
    rows = {r.category: r for r in db.scalars(select(LimitRule)).all()}
    per_row = db.get(Setting, PER_DIEM_KEY)

    rules = [{"category": Employee.CAT_GENDIR,
              "category_title": Employee.CATEGORY_TITLES[Employee.CAT_GENDIR],
              "checked": False, "air_max": None, "rail_max": None,
              "hotel_msk": None, "hotel_region": None, "spb_rail": None}]
    for category in EDITABLE_CATEGORIES:
        r = rows.get(category)
        if r is None:      # строку потеряли — показываем это, а не молчим
            continue
        rules.append({"category": r.category,
                      "category_title": Employee.CATEGORY_TITLES.get(r.category, r.category),
                      "checked": True,
                      "air_max": r.air_max, "rail_max": r.rail_max,
                      "hotel_msk": r.hotel_msk, "hotel_region": r.hotel_region,
                      "spb_rail": r.spb_rail})

    # «Последнее изменение» — самое свежее из обеих таблиц
    changed = [(r.updated_at, r.updated_by) for r in rows.values() if r.updated_at]
    if per_row is not None and per_row.updated_at:
        changed.append((per_row.updated_at, per_row.updated_by))
    last = max(changed, default=(None, None))

    return {
        "editable": can_edit_limits(user),
        "per_diem": per_diem(db),
        "updated_at": last[0], "updated_by": last[1],
        # Списки классов отдаём с сервера, чтобы выпадающие списки на экране и проверка
        # здесь не разошлись: впиши на экране слово, которого портал не знает, —
        # и проверка лимитов молча перестанет работать.
        "air_classes": list(AIR_RANK.keys()),
        "rail_classes": list(RAIL_RANK.keys()),
        "rules": rules,
    }


@router.put("")
def save_limits(data: LimitsIn, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)) -> dict:
    """Сохраняет вкладку целиком. Пишет в журнал только то, что действительно изменилось."""
    if not can_edit_limits(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Менять лимиты может генеральный директор, администратор портала "
                            "или сотрудник, которому это право выдано отдельно.")

    if {r.category for r in data.rules} != set(EDITABLE_CATEGORIES):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Ожидаются ровно три категории: руководство, ведущий менеджер, "
                            "старший менеджер / прочие. Строка генерального директора "
                            "не редактируется — его командировки не проверяются.")

    # Сначала проверяем ВСЁ, потом сохраняем: наполовину сохранённые нормы хуже,
    # чем несохранённые — по ним уже посчитают заявку.
    for item in data.rules:
        if item.air_max.strip().lower() not in AIR_RANK:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Класс авиабилета «{item.air_max}» портал не знает. "
                                f"Допустимо: {', '.join(AIR_RANK)}.")
        if item.rail_max.strip().lower() not in RAIL_RANK:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Класс ж/д «{item.rail_max}» портал не знает. "
                                f"Допустимо: {', '.join(RAIL_RANK)}.")

    now = datetime.utcnow()
    changes: list[str] = []

    for item in data.rules:
        row = db.get(LimitRule, item.category)
        if row is None:            # строку потеряли — создаём заново, а не падаем
            row = LimitRule(category=item.category, air_max="эконом", rail_max="купе",
                            hotel_msk=0, hotel_region=0, spb_rail=None)
            db.add(row)
        title = Employee.CATEGORY_TITLES.get(item.category, item.category)
        for field in ("air_max", "rail_max", "hotel_msk", "hotel_region", "spb_rail"):
            old = getattr(row, field)
            new = getattr(item, field)
            if field in ("air_max", "rail_max"):
                new = new.strip().lower()
            if old == new:
                continue
            shown_old = old if field in ("air_max", "rail_max") else _money(old)
            shown_new = new if field in ("air_max", "rail_max") else _money(new)
            changes.append(f"{title}, {FIELD_TITLES[field]}: {shown_old} → {shown_new}")
            setattr(row, field, new)
        if changes:
            row.updated_at, row.updated_by = now, user.full_name

    per_row = db.get(Setting, PER_DIEM_KEY)
    if per_row is None:
        per_row = Setting(key=PER_DIEM_KEY, value=str(DEFAULT_PER_DIEM))
        db.add(per_row)
    if per_row.value != str(data.per_diem):
        changes.append(f"суточные по РФ: {_money(int(per_row.value)) if per_row.value.isdigit() else per_row.value}"
                       f" → {_money(data.per_diem)}")
        per_row.value = str(data.per_diem)
        per_row.updated_at, per_row.updated_by = now, user.full_name

    for text in changes:
        log_action(db, "Изменены лимиты", text, None, user)
    db.commit()
    return {"saved": len(changes), "changes": changes}
```

⚠️ В цикле по строкам есть тонкость: `if changes:` внутри цикла ставит отметку «кто менял»
на строку, даже если изменилась соседняя. Это осознанно — отметка одна на сохранение,
и она отвечает на вопрос «кто последний трогал нормы», а не «какую строку».

- [ ] **Шаг 5: подключить роутер**

В `backend/app/main.py` строка 11 — дописать `limits as limits_api` в импорт:

```python
from app.api import auth, requests as requests_api, files as files_api, employees as employees_api, admin as admin_api, limits as limits_api
```

После строки 83 (`app.include_router(admin_api.router)`):

```python
app.include_router(limits_api.router)
```

- [ ] **Шаг 6: тесты должны пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_limits_edit.py
& '.\.venv\Scripts\python.exe' test_v40.py
```

Ожидается: `FAIL: 0` у обоих.

- [ ] **Шаг 7: проверить живьём на свободном порту**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONIOENCODING='utf-8'
Start-Process -NoNewWindow '.\.venv\Scripts\python.exe' '-m uvicorn app.main:app --port 8123'
```

Затем получить токен и дёрнуть эндпоинт (в другом окне):

```powershell
$t = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8123/api/auth/login `
      -ContentType 'application/json' `
      -Body '{"email":"nikolay.bordey@medfarmu.ru","password":"test123456"}').access_token
Invoke-RestMethod -Uri http://127.0.0.1:8123/api/limits -Headers @{Authorization="Bearer $t"}
```

Ожидается: объект с `editable: True`, `per_diem: 700` и четырьмя строками. Затем остановить процесс на 8123.

- [ ] **Шаг 8: коммит**

```bash
git add backend/app/api/limits.py backend/app/schemas/schemas.py backend/app/main.py backend/test_limits_edit.py
git commit -m "feat(лимиты): эндпоинты чтения и сохранения норм, каждое изменение — в журнал"
```

---

### Task 6: Экран — две вкладки в справочнике

**Files:**
- Create: `frontend/src/pages/EmployeesTab.tsx` (нынешнее содержимое справочника)
- Create: `frontend/src/pages/LimitsTab.tsx`
- Modify: `frontend/src/pages/EmployeesPage.tsx` (становится рамкой с вкладками)
- Modify: `frontend/src/menu.ts:13`

**Interfaces:**
- Consumes: `GET /api/limits`, `PUT /api/limits` (Task 5).

- [ ] **Шаг 1: вынести нынешний справочник в отдельный файл**

Скопировать содержимое `frontend/src/pages/EmployeesPage.tsx` в новый `frontend/src/pages/EmployeesTab.tsx`, изменив в нём ровно две вещи:

- имя функции: `export default function EmployeesTab() {`
- убрать заголовок страницы (он переезжает в рамку) — удалить блок:

```tsx
      <Typography.Title level={4} className="page-title" style={{ marginTop: 0, marginBottom: 16 }}>
        Справочник сотрудников
      </Typography.Title>
```

- [ ] **Шаг 2: написать вкладку лимитов**

Создать `frontend/src/pages/LimitsTab.tsx`:

```tsx
// Вкладка «Лимиты»: нормы командировочных расходов. Править может тот, кому сервер
// разрешил (поле editable) — у остальных поля неактивны и кнопки «Сохранить» нет.
import { useEffect, useState } from 'react'
import { Alert, App as AntdApp, Button, InputNumber, Select, Space, Table, Typography } from 'antd'
import { api, errorText } from '../api'

interface Rule {
  category: string
  category_title: string
  checked: boolean
  air_max: string | null
  rail_max: string | null
  hotel_msk: number | null
  hotel_region: number | null
  spb_rail: number | null
}

interface LimitsView {
  editable: boolean
  per_diem: number
  updated_at: string | null
  updated_by: string | null
  air_classes: string[]
  rail_classes: string[]
  rules: Rule[]
}

export default function LimitsTab() {
  const { message } = AntdApp.useApp()
  const [view, setView] = useState<LimitsView | null>(null)
  const [rules, setRules] = useState<Rule[]>([])
  const [perDiem, setPerDiem] = useState<number>(0)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setLoading(true)
    api.get<LimitsView>('/limits')
      .then(({ data }) => { setView(data); setRules(data.rules); setPerDiem(data.per_diem) })
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false))
  }
  useEffect(load, [])

  if (error) return <Alert type="error" showIcon message="Не удалось загрузить лимиты" description={error} />
  if (!view) return <Table rowKey="category" loading size="small" dataSource={[]} columns={[]} />

  const editable = view.editable
  const changed = perDiem !== view.per_diem ||
    JSON.stringify(rules) !== JSON.stringify(view.rules)

  const set = (category: string, field: keyof Rule, value: unknown) =>
    setRules((rows) => rows.map((r) => (r.category === category ? { ...r, [field]: value } : r)))

  const save = () => {
    setSaving(true)
    api.put('/limits', {
      per_diem: perDiem,
      rules: rules.filter((r) => r.checked).map((r) => ({
        category: r.category, air_max: r.air_max, rail_max: r.rail_max,
        hotel_msk: r.hotel_msk, hotel_region: r.hotel_region, spb_rail: r.spb_rail,
      })),
    })
      .then(({ data }) => { message.success(data.saved ? `Сохранено изменений: ${data.saved}` : 'Изменений не было'); load() })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setSaving(false))
  }

  const money = (r: Rule, field: 'hotel_msk' | 'hotel_region' | 'spb_rail') =>
    !r.checked ? <Typography.Text type="secondary">—</Typography.Text> : (
      <InputNumber min={0} max={1000000} step={100} disabled={!editable}
        style={{ width: 130 }} value={r[field]}
        placeholder={field === 'spb_rail' ? 'не проверяется' : undefined}
        onChange={(v) => set(r.category, field, v)} />
    )

  const classCell = (r: Rule, field: 'air_max' | 'rail_max', options: string[]) =>
    !r.checked ? <Typography.Text type="secondary">по факту</Typography.Text> : (
      <Select style={{ width: 130 }} disabled={!editable} value={r[field]}
        options={options.map((c) => ({ value: c, label: c }))}
        onChange={(v) => set(r.category, field, v)} />
    )

  const columns = [
    { title: 'Категория', dataIndex: 'category_title', width: 240,
      render: (v: string, r: Rule) => r.checked ? v
        : <Typography.Text type="secondary">{v} — не проверяется</Typography.Text> },
    { title: 'Класс авиабилета', width: 160,
      render: (_: unknown, r: Rule) => classCell(r, 'air_max', view.air_classes) },
    { title: 'Класс ж/д', width: 160,
      render: (_: unknown, r: Rule) => classCell(r, 'rail_max', view.rail_classes) },
    { title: 'Проживание Москва, ₽/сутки', width: 170,
      render: (_: unknown, r: Rule) => money(r, 'hotel_msk') },
    { title: 'Проживание регионы, ₽/сутки', width: 170,
      render: (_: unknown, r: Rule) => money(r, 'hotel_region') },
    { title: 'Потолок ж/д Москва↔Петербург, ₽', width: 190,
      render: (_: unknown, r: Rule) => money(r, 'spb_rail') },
  ]

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      {!editable && (
        <Alert type="info" showIcon message="Только просмотр"
          description="Менять лимиты может генеральный директор, администратор портала или сотрудник, которому это право выдано отдельно." />
      )}
      <Space>
        <Typography.Text>Суточные по РФ, ₽:</Typography.Text>
        <InputNumber min={0} max={100000} step={50} disabled={!editable}
          value={perDiem} onChange={(v) => setPerDiem(v ?? 0)} />
      </Space>
      <Table<Rule> rowKey="category" size="small" loading={loading} dataSource={rules}
        columns={columns} pagination={false} scroll={{ x: 'max-content' }} />
      <Typography.Text type="secondary">
        Пустой потолок ж/д Москва↔Петербург означает «не проверяется».
        Новые значения применяются к новым заявкам; в уже поданных проверка не пересчитывается.
      </Typography.Text>
      {view.updated_at && (
        <Typography.Text type="secondary">
          Последнее изменение: {view.updated_by ?? '—'}, {new Date(view.updated_at).toLocaleString('ru-RU')}
        </Typography.Text>
      )}
      {editable && (
        <Button type="primary" loading={saving} disabled={!changed} onClick={save}>
          Сохранить
        </Button>
      )}
    </Space>
  )
}
```

- [ ] **Шаг 3: превратить страницу в рамку с вкладками**

Полностью заменить `frontend/src/pages/EmployeesPage.tsx` на:

```tsx
// Справочник: сотрудники (из выгрузок 1С) и нормы командировочных расходов.
// Выбранная вкладка живёт в адресе (?tab=limits) — чтобы можно было прислать ссылку
// сразу на лимиты и чтобы обновление страницы не сбрасывало вкладку.
import { Card, Tabs, Typography } from 'antd'
import { useSearchParams } from 'react-router-dom'
import EmployeesTab from './EmployeesTab'
import LimitsTab from './LimitsTab'

export default function EmployeesPage() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'limits' ? 'limits' : 'employees'

  return (
    <>
      <Typography.Title level={4} className="page-title" style={{ marginTop: 0, marginBottom: 16 }}>
        Справочник
      </Typography.Title>
      <Card>
        <Tabs activeKey={tab} onChange={(key) => setParams(key === 'limits' ? { tab: 'limits' } : {})}
          items={[
            { key: 'employees', label: 'Сотрудники', children: <EmployeesTab /> },
            { key: 'limits', label: 'Лимиты', children: <LimitsTab /> },
          ]} />
      </Card>
    </>
  )
}
```

В `EmployeesTab.tsx` убрать внешний `<Card>` — он теперь в рамке, иначе получится
карточка в карточке. Это строки 70 и 89 исходного файла:

```tsx
      ) : (
        <>
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            ...
          </Space>
        </>
      )}
```

то есть `<Card>` → `<>` и `</Card>` → `</>`; `Card` убрать и из строки импорта
`import { Alert, Card, Grid, ... } from 'antd'`, иначе сборка упадёт на неиспользуемом
импорте (`noUnusedLocals`).

- [ ] **Шаг 4: переименовать пункт меню**

В `frontend/src/menu.ts` строка 13:

```ts
    { key: '/employees', label: 'Справочник' },
```

- [ ] **Шаг 5: собрать интерфейс**

```powershell
Set-Location C:\TravelmartIntegration\frontend
npm run build
```

Ожидается: сборка без ошибок TypeScript (`vite build` завершается `✓ built in …`).
Собранная папка `frontend/dist` в git **не попадает** (она в `frontend/.gitignore`) —
но именно её отдаёт сервер, поэтому без сборки правка не появится на экране,
а у владельца ещё нужен Ctrl+F5.

- [ ] **Шаг 6: проверить в браузере**

Поднять сервер на свободном порту и открыть `http://127.0.0.1:8123/employees?tab=limits`,
войдя директором (`nikolay.bordey@medfarmu.ru` / `test123456`):

- обе вкладки открываются, «Сотрудники» выглядит как раньше;
- строка генерального директора серая, поля в ней не редактируются;
- у «Старший менеджер / прочие» потолок ж/д пуст и подписан «не проверяется»;
- изменение суммы включает кнопку «Сохранить», после сохранения появляется строка
  «Последнее изменение»;
- войдя как `hr@medfarmu.ru`, видно плашку «Только просмотр», поля неактивны,
  кнопки «Сохранить» нет.

- [ ] **Шаг 7: коммит**

```bash
git add frontend/src/pages/EmployeesPage.tsx frontend/src/pages/EmployeesTab.tsx frontend/src/pages/LimitsTab.tsx frontend/src/menu.ts
git commit -m "feat(интерфейс): справочник с вкладками «Сотрудники» и «Лимиты»"
```

---

### Task 7: Документация и итоговая проверка

**Files:**
- Modify: `CLAUDE.md` (точечная правка, не пересоздавать)
- Modify: `docs/КОНТЕКСТ — передача агенту.md`
- Modify: `docs/Карта функционала (рабочий список).md`

- [ ] **Шаг 1: прогнать все тесты**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
foreach ($t in 'test_ad_login','test_backup','test_booking_fact','test_corteos','test_finalize','test_handoff','test_limits_edit','test_module3','test_module5','test_module15','test_ticketing','test_v40','test_validation','test_visibility') {
  Write-Host "== $t"; & '.\.venv\Scripts\python.exe' "$t.py" | Select-Object -Last 2
}
```

Ожидается: у всех четырнадцати `FAIL: 0`. Любой красный — чинить до конца задачи.

- [ ] **Шаг 2: обновить CLAUDE.md**

Добавить в раздел с историей решений (после блока про «Согласующий по AD» / в конец списка сделанного) абзац:

```markdown
### ✅ Лимиты стали редактируемыми (2026-08-03)
Нормы командировочных расходов больше не в коде: таблицы `limit_rules` (три категории;
у генерального директора строки нет — его заявки не проверяются) и `settings`
(суточные по РФ). Заполняются нынешними значениями при первом старте, правки перезапуск
не затирает. Экран: «Справочник» → вкладки «Сотрудники» и «Лимиты» (`/employees?tab=limits`).
Правят: генеральный директор, администраторы и почты из настройки `LIMITS_EDITORS`
(роль для этого НЕ заводим — роль в портале одна, выдав новую, отняли бы прежнюю).
Классы принимаются только из известных портала слов, иначе проверка лимитов молча
перестаёт работать. Каждое изменение — в общий журнал, с прежним и новым значением.
Попутно: число 700 было продублировано в `limits.py` и `excel_service.py` — теперь
источник один; пропавшая строка норм даёт «недостаточно данных», а не «не проверяется»
(раньше опечатка в коде категории снимала проверку целиком).
Тест: `backend/test_limits_edit.py`.
```

- [ ] **Шаг 3: обновить контекст передачи**

В `docs/КОНТЕКСТ — передача агенту.md`:
- в разделе «Как запускать» изменить «Всего **тринадцать**» на «Всего **четырнадцать**»
  и дописать `test_limits_edit` в список;
- удалить раздел «🔜 После неё: вкладки в справочнике + редактируемые лимиты» — работа сделана;
- в «Начни отсюда» отметить, что для Кабановой нужно вписать почту в `LIMITS_EDITORS`
  в `backend/.env` и перезапустить портал (иначе право у неё не появится).

- [ ] **Шаг 4: обновить карту функционала**

В `docs/Карта функционала (рабочий список).md` отметить лимиты как редактируемые
(найти строку про лимиты и дописать «правятся на экране: Справочник → Лимиты»).

- [ ] **Шаг 5: коммит**

```bash
git add CLAUDE.md "docs/КОНТЕКСТ — передача агенту.md" "docs/Карта функционала (рабочий список).md"
git commit -m "docs: лимиты правятся на экране — записано в правила, контекст и карту"
```

- [ ] **Шаг 6: сказать владельцу, что от него нужно**

Одним сообщением, простыми словами:
1. вписать в `backend/.env` строку `LIMITS_EDITORS=valentina.kabanova@medfarmu.ru`;
2. перезапустить портал (иначе новые таблицы не создадутся и экран не появится);
3. после перезапуска — Ctrl+F5 в браузере;
4. отправить ветку на GitHub (`git push origin feature/limits-editing`) — у агента отправка заблокирована.
