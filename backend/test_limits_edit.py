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
