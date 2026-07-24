# Финализация оформления (адаптер под API, HR пассивен): план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Шаги — чекбоксы.

**Goal:** Убрать HR из цепочки; «Титул»+1С делаются из данных оформления (`BookingData`) адаптером, а не из PDF; до API офис-менеджер вводит данные вручную.

**Architecture:** Сервис-адаптер `booking_finalize.finalize_from_booking` (Титул из данных + письма + 1С + СБИС). Эндпоинт finalize (офис-менеджер, интерим) и заглушка callback (API) — оба зовут адаптер. Этап `hr_processing` убран из цепочки.

**Tech Stack:** Python 3.12 + FastAPI + SQLAlchemy, React + TS + Ant Design.

## Global Constraints
- Python — ТОЛЬКО venv: `C:\TravelmartIntegration\backend\.venv\Scripts\python.exe`. Системный не использовать.
- Тесты (PowerShell): `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & '<venv>' <файл>`. Фронт: `Set-Location C:\TravelmartIntegration\frontend; npm run build`. Bash-tool ненадёжен — PowerShell.
- Тесты — отдельные скрипты в стиле `test_ticketing.py`. Не pytest.
- Комментарии/тексты — русский. Ponytail. Ветка `feature/booking-finalization`, коммиты по шагам.
- Роли: `Role.OFFICE_MANAGER`, `Role.HR`, `Role.DIRECTOR`, `Role.DEPT_HEAD`, `Role.EMPLOYEE`. Этапы: `Stage.OFFICE_MANAGER`, `Stage.HR_PROCESSING` (убирается из цепочки, константа остаётся для миграции), `Stage.SBIS_SIGNING`.
- `TripDates` (pdf_service): поля `date_departure, date_arrival, destination_city, passenger, outbound_is_first`; `days` — property.

---

## Task 1: Адаптер финализации (сервис) + BookingData + store_titul + заглушка callback

**Files:**
- Modify: `backend/app/services/excel_service.py` (добавить `store_titul`)
- Create: `backend/app/services/booking_finalize.py`
- Create: `backend/app/integrations/travelmart.py`
- Test: `backend/test_finalize.py`

- [ ] **Step 1: `store_titul` в `excel_service.py`** — в конец файла:

```python
def store_titul(db, req, trip, trip_type: str, purpose: str) -> Path:
    """Формирует «Титул» и сохраняет файл-запись (заменяя старую). Возвращает путь к файлу."""
    from sqlalchemy import select
    from app.models.models import FileRecord
    out_dir = STORAGE_DIR / "requests" / str(req.id)
    generated = generate_reports(req, trip, trip_type, purpose, out_dir)
    titul_path = generated[0][1]
    for rec in db.scalars(select(FileRecord).where(
            FileRecord.request_id == req.id,
            FileRecord.file_type == FileRecord.EXCEL_TITUL)).all():
        Path(rec.path).unlink(missing_ok=True)
        db.delete(rec)
    db.add(FileRecord(request_id=req.id, file_type=FileRecord.EXCEL_TITUL,
                      path=str(titul_path), original_name=titul_path.name))
    req.trip_type = trip_type
    return titul_path
```

- [ ] **Step 2: Написать падающий тест** — `backend/test_finalize.py`:

```python
# -*- coding: utf-8 -*-
"""Тесты адаптера финализации (Титул из данных, HR пассивен). Запуск: python test_finalize.py"""
import io, sys
from datetime import date, timedelta
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa
from app.core.config import settings
settings.ONEC_ENABLED = False

from sqlalchemy import select
from app.models.db import SessionLocal
from app.models.models import User, Role, Request, Stage, FileRecord, Notification
from app.schemas.schemas import RequestCreateIn
from app.api.requests import create_request
from app.services.booking_finalize import BookingData, finalize_from_booking
from fastapi import HTTPException

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()
director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
d1 = date.today() + timedelta(days=8); d2 = d1 + timedelta(days=2)
created = []

def _mk(name="Антипов Степан Александрович", payer="МФД"):
    data = RequestCreateIn(employee_name=name, payer=payer, destination_city="Санкт-Петербург",
        date_start=d1, date_end=d2, purpose="Решение рабочих вопросов",
        trip_composition="билеты и отель", transport_type="ж/д", transport_class="купе",
        accommodation_cost=5000)
    out = create_request(data, db, director); created.append(out["id"])
    r = db.get(Request, out["id"]); r.stage = Stage.OFFICE_MANAGER; db.commit()
    return r

print("=== 1. Финализация из данных (мок BookingData) ===")
req = _mk()
booking = BookingData(passenger="Антипов Степан Александрович", date_departure=d1, date_arrival=d2,
                      destination_city="Санкт-Петербург", trip_number="7001234", transport_cost=4500)
res = finalize_from_booking(db, req, booking, ticket_pdfs=None)
db.commit()
check("этап → На подписании в СБИС", req.stage == Stage.SBIS_SIGNING, req.stage)
check("тип авто = МФД", req.trip_type == "МФД", req.trip_type)
check("№ командировки проставлен", req.external_id == "7001234", req.external_id)
titul = db.scalar(select(FileRecord).where(FileRecord.request_id == req.id, FileRecord.file_type == FileRecord.EXCEL_TITUL))
check("«Титул» сформирован из данных", titul is not None and Path(titul.path).exists())
notes = [n.subject for n in db.scalars(select(Notification).where(Notification.request_id == req.id)).all()]
check("письмо «Титул» в бухгалтерию", any("Командировка МФД" in s for s in notes), notes[-3:])

print("=== 2. Тип не определить → 422 ===")
req2 = _mk(name="Неизвестный Сотрудник Петрович", payer=None)
try:
    finalize_from_booking(db, req2, BookingData(passenger="Неизвестный Сотрудник Петрович",
        date_departure=d1, date_arrival=d2, destination_city="Казань"), None)
    check("неопределимый тип → отклонено", False, "не было исключения")
except HTTPException as e:
    check("неопределимый тип → 422", e.status_code == 422, e.status_code)

print("=== 3. Даты перепутаны → 422 ===")
req3 = _mk()
try:
    finalize_from_booking(db, req3, BookingData(passenger="Антипов Степан Александрович",
        date_departure=d2, date_arrival=d1, destination_city="Санкт-Петербург"), None)
    check("даты наоборот → отклонено", False, "не было исключения")
except HTTPException as e:
    check("даты наоборот → 422", e.status_code == 422, e.status_code)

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

- [ ] **Step 3: Запустить — упадёт** (`ModuleNotFoundError: booking_finalize`).

- [ ] **Step 4: Создать `backend/app/services/booking_finalize.py`:**

```python
"""Адаптер финализации оформления: из данных оформления (BookingData) — «Титул», письма, 1С, СБИС.

Источник данных не важен: сейчас их вводит офис-менеджер вручную, позже придут по API
(integrations/travelmart.py). «Титул» собирается из ДАННЫХ, а не из PDF-билетов.
"""
from dataclasses import dataclass
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.models import Request, Employee, Decision, Stage, FileRecord
from app.services.pdf_service import TripDates
from app.services.excel_service import store_titul, STORAGE_DIR
from app.services.notify import plan_email, notify_stage
from app.services.audit import log_action
from app.integrations.onec_zup import create_trip_in_1c
from app.core.config import settings


@dataclass
class BookingData:
    passenger: str
    date_departure: date
    date_arrival: date
    destination_city: str
    trip_number: str | None = None
    transport_cost: float | None = None


def _trip_type(db: Session, req: Request):
    emp = db.get(Employee, req.employee_id) if req.employee_id else None
    tt = (emp.organization if emp else None) or (req.payer if req.payer in ("МФД", "МФО") else None)
    return tt, emp


def finalize_from_booking(db: Session, req: Request, booking: BookingData,
                          ticket_pdfs: list[tuple[str, bytes]] | None = None,
                          actor=None) -> dict:
    """Из данных оформления: «Титул» → билеты сотруднику → «Титул» в бухгалтерию →
    уведомление HR → создание в 1С → этап «На подписании в СБИС». Не парсит PDF."""
    trip_type, employee = _trip_type(db, req)
    if trip_type not in ("МФД", "МФО"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Не удалось определить тип (МФД/МФО): сотрудник не найден в справочнике "
                            "или у него не указана организация. Добавьте сотрудника в справочник.")
    if booking.date_arrival < booking.date_departure:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Дата прибытия не может быть раньше даты выбытия.")
    purpose = (req.purpose or "").strip()
    if len(purpose) < 3:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Не указана цель поездки — заполните её в заявке.")

    # «Титул» из данных (без PDF-парсинга)
    trip = TripDates(date_departure=booking.date_departure, date_arrival=booking.date_arrival,
                     destination_city=booking.destination_city, passenger=booking.passenger,
                     outbound_is_first=True)
    titul_path = store_titul(db, req, trip, trip_type, purpose)

    # PDF-билеты (если переданы) — сохраняем как файлы заявки
    saved_pdfs: list[tuple[str, bytes]] = []
    if ticket_pdfs:
        import re
        dirp = STORAGE_DIR / "requests" / str(req.id); dirp.mkdir(parents=True, exist_ok=True)
        types = [FileRecord.PDF_DEPARTURE, FileRecord.PDF_ARRIVAL]
        from sqlalchemy import select as _sel
        for i, (name, content) in enumerate(ticket_pdfs[:2]):
            safe = re.sub(r'[\\/:*?"<>|]+', "_", name or f"билет_{i+1}.pdf")
            p = dirp / safe; p.write_bytes(content)
            # заменяем старую запись этого типа
            for old in db.scalars(_sel(FileRecord).where(FileRecord.request_id == req.id,
                                   FileRecord.file_type == types[i])).all():
                db.delete(old)
            db.add(FileRecord(request_id=req.id, file_type=types[i], path=str(p), original_name=safe))
            saved_pdfs.append((safe, content))

    if booking.trip_number and not req.external_id:
        req.external_id = booking.trip_number

    # Письма: билеты сотруднику, «Титул» в бухгалтерию, уведомление HR
    emp_atts = saved_pdfs or None
    notify_stage(db, req, "employee",
                 f"Командировка №{req.external_id or req.id}: билеты оформлены",
                 "Командировка оформлена. Билеты — во вложении (если приложены).", None)
    if emp_atts:
        for to in ([req.employee_email] if req.employee_email else []):
            plan_email(db, req.id, to, f"Билеты по командировке №{req.external_id or req.id}",
                       "Билеты по вашей командировке во вложении.", attachments=emp_atts)
    fio = booking.passenger
    if titul_path.exists():
        plan_email(db, req.id, settings.TITUL_EMAIL, f"Командировка {trip_type}",
                   f"Коллеги, добрый день!\nНаправляю информацию о командировке {fio} ({trip_type}) "
                   f"с {trip.date_departure:%d.%m}–{trip.date_arrival:%d.%m}. Просьба принять в работу. Спасибо!",
                   attachments=[(titul_path.name, titul_path.read_bytes())])
    notify_stage(db, req, "hr",
                 f"Командировка №{req.external_id or req.id}: оформлена",
                 "Командировка оформлена, билеты отправлены сотруднику. Информационно, действий не требуется.",
                 None)

    # Создание в 1С:ЗУП
    onec = create_trip_in_1c(req, employee)

    db.add(Decision(request_id=req.id, stage=Stage.OFFICE_MANAGER,
                    user_id=getattr(actor, "id", None),
                    user_name=getattr(actor, "full_name", None) or "Система (оформление)",
                    decision=Decision.TICKETS_ISSUED, comment=f"Оформлено; тип {trip_type}"))
    db.add(Decision(request_id=req.id, stage=Stage.SBIS_SIGNING, user_id=None,
                    user_name="1С:ЗУП (автоматически)", decision=Decision.VERIFIED,
                    comment=onec.get("status")))
    req.stage = Stage.SBIS_SIGNING
    notify_stage(db, req, "accounting",
                 f"Командировка №{req.external_id or req.id}: оформлена и передана в СБИС",
                 "Командировка оформлена, «Титул» сформирован и отправлен в бухгалтерию, "
                 "создана в 1С:ЗУП и передана в СБИС на подписание. Письмо информативное.",
                 [("Тип", trip_type), ("Создание в 1С:ЗУП", onec.get("status", "—"))])
    log_action(db, "Оформление финализировано: Титул + 1С",
               f"Тип {trip_type}; {onec.get('status', '')}", req.id, actor)
    return {"ok": True, "trip_type": trip_type, "onec": onec.get("status", "")}
```

- [ ] **Step 5: Заглушка callback** — `backend/app/integrations/travelmart.py`:

```python
"""Заглушка приёма данных оформления от API TravelMart (Corteos).

Когда подключат API, сюда придёт callback с данными оформления. Функция маппит их в BookingData
и вызывает тот же адаптер, что и ручной ввод офис-менеджера. Пока НЕ активна (нет API).
"""
from datetime import date

from sqlalchemy.orm import Session

from app.models.models import Request
from app.services.booking_finalize import BookingData, finalize_from_booking


def on_booking_callback(db: Session, req: Request, payload: dict) -> dict:
    """Маппит payload API → BookingData → finalize_from_booking. Заглушка под будущий API."""
    booking = BookingData(
        passenger=payload.get("passenger") or req.employee_name,
        date_departure=date.fromisoformat(payload["date_departure"]),
        date_arrival=date.fromisoformat(payload["date_arrival"]),
        destination_city=payload.get("destination_city") or req.destination_city,
        trip_number=payload.get("trip_number"),
        transport_cost=payload.get("transport_cost"),
    )
    pdfs = payload.get("ticket_pdfs")  # список (имя, байты), когда появится
    return finalize_from_booking(db, req, booking, ticket_pdfs=pdfs)
```

- [ ] **Step 6: Запустить тест — пройдёт** (`test_finalize.py` без FAIL).

- [ ] **Step 7: Коммит**

```bash
git add backend/app/services/excel_service.py backend/app/services/booking_finalize.py backend/app/integrations/travelmart.py backend/test_finalize.py
git commit -m "feat(finalize): адаптер финализации оформления (Титул из данных, письма, 1С) + заглушка callback"
```

---

## Task 2: Убрать этап HR из цепочки (state-machine)

**Files:**
- Modify: `backend/app/models/models.py` (`Stage.ORDER`)
- Modify: `backend/app/services/workflow.py`
- Modify: `backend/app/api/requests.py` (`_timeline` — список этапов)
- Modify: `backend/app/services/notify.py` (`_chain_rows` — список этапов)
- Modify: `backend/app/main.py` (миграция)
- Test: `backend/test_v40.py`, `backend/test_ticketing.py` (привести к новой цепочке)

- [ ] **Step 1: `Stage.ORDER`** — убрать `HR_PROCESSING`:
```python
    ORDER = [DEPT_HEAD_REVIEW, DIRECTOR_REVIEW, OFFICE_MANAGER, SBIS_SIGNING]
```

- [ ] **Step 2: `workflow.py`** —
  - `ALLOWED_ACTIONS`: убрать ключи `Stage.OFFICE_MANAGER` и `Stage.HR_PROCESSING` (этап оформления
    завершается эндпоинтом finalize, а не generic-действием):
    ```python
    ALLOWED_ACTIONS = {
        Stage.DEPT_HEAD_REVIEW: {"approve", "reject"},
        Stage.DIRECTOR_REVIEW: {"approve", "return"},
    }
    ```
  - `STAGE_ROLES`: убрать `HR_PROCESSING`; оставить `OFFICE_MANAGER: Role.OFFICE_MANAGER` (используется
    эндпоинтом finalize для проверки роли). Итог:
    ```python
    STAGE_ROLES = {
        Stage.DEPT_HEAD_REVIEW: Role.DEPT_HEAD,
        Stage.DIRECTOR_REVIEW: Role.DIRECTOR,
        Stage.OFFICE_MANAGER: Role.OFFICE_MANAGER,
    }
    ```
  - Удалить функции `_issued` и `_verified` и их записи в `handler`-словаре и `ACTION_TITLES`
    (`"issued"`, `"verified"`). `handler` оставить только `approve/reject/return`.
  - В `_approve`, ветка `Stage.DIRECTOR_REVIEW`: заменить текст письма офис-менеджеру на:
    «Заявка согласована. Оформите заказ на сайте smart.travelmart.ru, затем в карточке заявки введите
    данные оформления (даты, город, № командировки) и приложите билеты — портал сформирует «Титул»,
    отправит билеты сотруднику и создаст командировку в 1С.» Текст сотруднику оставить.

- [ ] **Step 3: `requests.py::_timeline`** — в списке этапов убрать `Stage.HR_PROCESSING`:
```python
    for stage in [Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW, Stage.OFFICE_MANAGER, Stage.SBIS_SIGNING]:
```

- [ ] **Step 4: `notify.py::_chain_rows`** — тот же список этапов без `HR_PROCESSING`:
```python
    for stage in [Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW, Stage.OFFICE_MANAGER, Stage.SBIS_SIGNING]:
```

- [ ] **Step 5: `main.py`** — миграция зависших заявок, рядом с существующими `_safe_exec`:
```python
    _safe_exec(_conn, "UPDATE requests SET stage='office_manager' WHERE stage='hr_processing'")
```

- [ ] **Step 6: Привести тесты к новой цепочке.**
  - `test_v40.py` шаг 5: убрать проверки «после Оформлено → HR» и связанные с `issued`/HR; оставить
    «после директора → office_manager». Убрать импорт/использование `Stage.HR_PROCESSING`, если ломается.
  - `test_ticketing.py`: этот тест был про этап оформления «issued→HR». Переписать под новую цепочку:
    проверить «после директора → office_manager», что на этапе office_manager у офис-менеджера НЕТ
    generic-кнопок (`available_actions` пуст) и что HR не может действовать; финализацию через эндпоинт
    проверяет отдельный тест (Task 3). Уборку заявки сохранить.

- [ ] **Step 7: Прогон** — `test_v40.py`, `test_ticketing.py`, `test_visibility.py`, `test_module3.py`, `test_finalize.py` — все зелёные.

- [ ] **Step 8: Коммит**

```bash
git add backend/app/models/models.py backend/app/services/workflow.py backend/app/api/requests.py backend/app/services/notify.py backend/app/main.py backend/test_v40.py backend/test_ticketing.py
git commit -m "feat(finalize): убрать этап HR из цепочки (офис-менеджер финализирует, HR пассивен)"
```

---

## Task 3: Эндпоинт финализации (офис-менеджер) + чистка files.py

**Files:**
- Modify: `backend/app/api/files.py` (удалить HR-поток, добавить эндпоинт finalize)
- Test: `backend/test_finalize.py` (дополнить сквозным через эндпоинт)

- [ ] **Step 1: Убрать HR-поток в `files.py`** — удалить `upload_tickets` (`POST /{id}/tickets`),
  `generate_excel` (`POST /{id}/reports`), `ReportGenIn`, `_require_hr_stage`, `EXCEL_TYPES`; почистить
  ставшие лишними импорты (`analyze_pair`, `generate_reports`, `plan_email`, `settings`, `UploadFile`/`File`
  оставить — нужны новому эндпоинту; `BaseModel/Field` — оставить для схемы ниже). `_request_dir`/`_safe_name`/
  `_replace_file_record`/`list_files`/`download_file`/`delete_file`/`_files_out` — оставить.

- [ ] **Step 2: Добавить эндпоинт finalize** в `files.py`:

```python
@router.post("/{request_id}/finalize")
async def finalize_booking(request_id: int,
                           date_departure: str = Form(...),
                           date_arrival: str = Form(...),
                           destination_city: str = Form(...),
                           passenger: str = Form(""),
                           trip_number: str = Form(""),
                           transport_cost: str = Form(""),
                           tickets: list[UploadFile] = File(default=[]),
                           db: Session = Depends(get_db),
                           user: User = Depends(get_current_user)):
    """Офис-менеджер вводит данные оформления → портал финализирует (Титул+письма+1С+СБИС).
    Временный ручной мостик; при подключении API этот же адаптер заполнится автоматически."""
    from datetime import date as _date
    from app.services.booking_finalize import BookingData, finalize_from_booking
    req = _get_request(db, request_id)
    if user.role != Role.OFFICE_MANAGER:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Оформление финализирует офис-менеджер.")
    if req.stage != Stage.OFFICE_MANAGER:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Финализация доступна только на этапе оформления "
                            f"(сейчас: «{Stage.TITLES.get(req.stage, req.stage)}»).")
    try:
        booking = BookingData(
            passenger=(passenger.strip() or req.employee_name),
            date_departure=_date.fromisoformat(date_departure),
            date_arrival=_date.fromisoformat(date_arrival),
            destination_city=destination_city.strip() or req.destination_city,
            trip_number=(trip_number.strip() or None),
            transport_cost=float(transport_cost) if transport_cost.strip() else None,
        )
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Проверьте даты и стоимость.")
    pdfs = [(f.filename or "билет.pdf", await f.read()) for f in tickets if f.filename]
    finalize_from_booking(db, req, booking, ticket_pdfs=pdfs, actor=user)
    db.commit()
    return {"ok": True, "stage": req.stage, "files": _files_out(db, req)}
```
(добавить импорт `Form` в строку `from fastapi import ...`.)

- [ ] **Step 3: Дополнить `test_finalize.py`** — сквозной через эндпоинт (перед уборкой):

```python
print("=== 4. Сквозной через эндпоинт finalize (офис-менеджер) ===")
from app.api.files import finalize_booking
import asyncio
om = db.query(User).filter(User.email == "irina.yudina@medfarmu.ru").first()
req4 = _mk()
res = asyncio.get_event_loop().run_until_complete(finalize_booking(
    req4.id, date_departure=d1.isoformat(), date_arrival=d2.isoformat(),
    destination_city="Санкт-Петербург", passenger="", trip_number="7009999",
    transport_cost="", tickets=[], db=db, user=om))
check("эндпоинт: этап → СБИС", res["stage"] == Stage.SBIS_SIGNING, res["stage"])
```

- [ ] **Step 4: Прогон** — `test_finalize.py` без FAIL; регрессия `test_ticketing.py`/`test_v40.py`/`test_visibility.py`/`test_module3.py` зелёные. Импорт `import app.api.files` без ошибок.

- [ ] **Step 5: Коммит**

```bash
git add backend/app/api/files.py backend/test_finalize.py
git commit -m "feat(finalize): эндпоинт финализации офис-менеджером + чистка HR-потока files.py"
```

---

## Task 4: Фронтенд — форма оформления офис-менеджера, убрать карточку HR

**Files:**
- Modify: `frontend/src/pages/RequestDetail.tsx`

- [ ] **Step 1: Убрать HR-документы.** Удалить карточку «Документы: билеты и Excel-отчёты» в части HR
  (загрузка 2 PDF, выбор типа, «Сформировать Excel»/«Проверено», состояния `fileDep/fileArr/parsed/docsBusy/tripType`,
  функции `uploadTickets/generateExcel/pickDep/pickArr`). Список файлов со скачиванием — оставить (карточка «Документы»
  в режиме просмотра для всех участников). Действие `verified`/`issued` в модалках — удалить (их больше нет).

- [ ] **Step 2: Добавить форму финализации для офис-менеджера** на этапе `office_manager` (роль office_manager).
  Форма: даты выбытия/прибытия (`DatePicker.RangePicker`, по умолчанию из заявки), город (по умолчанию из заявки),
  № командировки, стоимость, загрузка PDF-билетов (`Upload`, до 2). Кнопка «Оформлено и финализировать» →
  `POST /api/requests/${id}/finalize` (multipart FormData: date_departure, date_arrival, destination_city,
  passenger(''), trip_number, transport_cost, tickets[]). После успеха — `message.success` + `load()`.
  Показывать только если `req.stage === 'office_manager' && me.role === 'office_manager'`. Кнопку «Перейти в TravelMart»
  оставить рядом. Тексты на русском, дизайн-правила проекта соблюсти (без размытия, сцены не трогать).

- [ ] **Step 3: Сборка** — `npm run build` без ошибок TypeScript.

- [ ] **Step 4: Коммит**

```bash
git add frontend/src/pages/RequestDetail.tsx
git commit -m "feat(finalize): форма оформления офис-менеджера, HR-карточка убрана"
```

---

## Self-Review
- Убрать HR из цепочки → Task 2. Адаптер (Титул из данных) → Task 1. Ручной ввод офис-менеджера → Task 3+4. Заглушка API → Task 1.
- `store_titul`/`finalize_from_booking`/`BookingData`/`on_booking_callback` согласованы между задачами.
- Пограничные: тип не определить (422), даты наоборот (422) — Task 1 тест. Миграция hr_processing→office_manager — Task 2.
- Регрессионные тесты приводятся к новой цепочке в Task 2 (иначе упадут на удалённых issued/verified).
- ONEC в тестах выключен.
