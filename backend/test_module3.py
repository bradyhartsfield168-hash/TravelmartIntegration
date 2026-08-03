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
# Уборка. Записи файлов удаляем обязательно: заявка, созданная директором, теперь
# проходит согласование целиком и формирует «Титул», а SQLite выдаёт номера удалённых
# заявок заново — брошенная запись прицепилась бы к чужой заявке следующего теста.
from pathlib import Path as _P
from app.models.models import FileRecord as _FR
for _id in created:
    for _f in db.query(_FR).filter(_FR.request_id == _id).all():
        _P(_f.path).unlink(missing_ok=True); db.delete(_f)
    r = db.get(Request, _id)
    if r:
        for dec in r.decisions: db.delete(dec)
        db.delete(r)
db.commit()

db.close()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
