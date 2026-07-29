# -*- coding: utf-8 -*-
"""Модуль 15: роль администратора, справочник, журнал. Запуск: python test_module15.py"""
import io, sys
from datetime import date, timedelta
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  (миграции + сиды при импорте)
from fastapi import HTTPException
from app.models.db import SessionLocal
from app.models.models import User, Request, Role, Stage
from app.services.visibility import can_view

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()
d1 = date.today() + timedelta(days=5); d2 = d1 + timedelta(days=2)

admin = User(id=801, full_name="Администратор портала", email="admin@medfarmu.ru", role=Role.ADMIN)
staff = User(id=802, full_name="Иванов Иван Иванович", email="ivanov@medfarmu.ru", role=Role.EMPLOYEE)
req = Request(id=8801, employee_name="Кто-то Другой", employee_email="other@medfarmu.ru",
              employee_id=None, destination_city="Казань", destination_country="Россия",
              date_start=d1, date_end=d2, stage=Stage.DIRECTOR_REVIEW)

print("=== Роль администратора ===")
check("роль есть в справочнике ролей", Role.ADMIN in Role.ALL and Role.ADMIN in Role.TITLES)
check("администратор видит чужую заявку", can_view(admin, req, None, None) is True)
check("сотрудник чужую не видит", can_view(staff, req, None, None) is False)

db.close()
print(f"\nИтого: {ok} OK, {fail} FAIL")
sys.exit(1 if fail else 0)
