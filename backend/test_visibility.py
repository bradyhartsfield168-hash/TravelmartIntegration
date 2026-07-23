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
