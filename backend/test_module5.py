# -*- coding: utf-8 -*-
"""Модуль 5: согласует только СВОЙ руководитель отдела. Запуск: python test_module5.py"""
import io, sys
from datetime import date, timedelta
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  (миграции + сиды при импорте)
from fastapi import HTTPException
from app.models.db import SessionLocal
from app.models.models import User, Request, Role, Stage, Employee
from app.services.employees import find_employee
from app.services.workflow import can_act, perform_action

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()
d1 = date.today() + timedelta(days=5); d2 = d1 + timedelta(days=2)

# Свой руководитель (Виноградов ведёт отдел Антипова) и руководитель ЧУЖОГО отдела
antipov = find_employee(db, "Антипов Степан Александрович")
vino = find_employee(db, "Виноградов Алексей Евгеньевич")
check("сотрудники есть в справочнике", antipov is not None and vino is not None)
alien = db.query(Employee).filter(Employee.is_dept_head == True,
                                  Employee.department != vino.department).first()
check("нашёлся руководитель другого отдела", alien is not None,
      f"отделы: {vino.department if vino else '-'}")

own_head = User(id=901, full_name=vino.full_name, email="vino@medfarmu.ru", role=Role.DEPT_HEAD)
alien_head = User(id=902, full_name=alien.full_name, email="alien@medfarmu.ru", role=Role.DEPT_HEAD)
director = User(id=903, full_name="Бордей Николай", email="nikolay.bordey@medfarmu.ru",
                role=Role.DIRECTOR)

req = Request(id=9901, employee_name=antipov.full_name, employee_email="antipov@medfarmu.ru",
              employee_id=antipov.id, destination_city="Санкт-Петербург",
              destination_country="Россия", date_start=d1, date_end=d2,
              stage=Stage.DEPT_HEAD_REVIEW)

check("свой руководитель может действовать", can_act(db, own_head, req) is True)
check("руководитель чужого отдела НЕ может", can_act(db, alien_head, req) is False)
check("директор не действует на этапе руководителя", can_act(db, director, req) is False)

# Через машину состояний: чужой руководитель получает 403 и заявка не двигается
try:
    perform_action(db, req, alien_head, "approve", None, Stage.DEPT_HEAD_REVIEW)
    check("чужой руководитель отбит машиной состояний", False, "действие прошло!")
except HTTPException as e:
    check("чужой руководитель отбит машиной состояний (403)", e.status_code == 403, e.detail)
check("этап не сдвинулся после отказа в правах", req.stage == Stage.DEPT_HEAD_REVIEW)

# Свой руководитель проводит заявку дальше
perform_action(db, req, own_head, "approve", None, Stage.DEPT_HEAD_REVIEW)
check("свой руководитель согласовал → этап директора", req.stage == Stage.DIRECTOR_REVIEW)

db.rollback(); db.close()
print(f"\nИтого: {ok} OK, {fail} FAIL")
sys.exit(1 if fail else 0)
