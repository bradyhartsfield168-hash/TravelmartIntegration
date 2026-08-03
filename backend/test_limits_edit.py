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

print("\n--- 5. Суточные попадают в «Титул» из базы ---")
import openpyxl
from datetime import date, timedelta
from app.models.models import Request, User, Role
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

print(f"\nИТОГО: OK: {ok}, FAIL: {fail}")
sys.exit(1 if fail else 0)
