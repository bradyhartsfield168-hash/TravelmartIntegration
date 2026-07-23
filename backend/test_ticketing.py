# -*- coding: utf-8 -*-
"""Сквозной тест этапа «Оформление билетов (офис-менеджер)» — схема-«мостик» TravelMart.

Маршрут: создание → руководитель отдела → директор → ОФОРМЛЕНИЕ (Ирина) → HR.
Проверяем: переходы, права (только офис-менеджер или директор), защиту от чужих ролей.

Запуск (из папки backend):  python test_ticketing.py
"""
import io
import sys
from datetime import date, timedelta

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  (миграция + сиды при импорте)
from app.models.db import SessionLocal
from app.models.models import User, Stage, Decision, Request
from app.schemas.schemas import RequestCreateIn, ActionIn
from app.api.requests import create_request, do_action, available_actions
from fastapi import HTTPException

ok = 0
fail = 0


def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  [OK] {name}")
    else:
        fail += 1
        print(f"  [FAIL] {name} {extra}")


db = SessionLocal()
director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
dept_head_user = db.query(User).filter(User.email == "dept.head@medfarmu.ru").first()
office_manager = db.query(User).filter(User.email == "irina.yudina@medfarmu.ru").first()
hr = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
check("учётка офис-менеджера (Ирина) существует", office_manager is not None)

d1 = date.today() + timedelta(days=10)
d2 = d1 + timedelta(days=2)

print("\n=== 1. Создание и согласования до директора ===")
data = RequestCreateIn(
    employee_name="Антипов Степан Александрович", payer="МФД",
    destination_city="Санкт-Петербург", destination_country="Россия",
    date_start=d1, date_end=d2, purpose="Решение рабочих вопросов",
    trip_composition="билеты и отель", transport_type="ж/д",
    transport_class="купе", accommodation_cost=5000)
out = create_request(data, db, director)
rid = out["id"]
out = do_action(rid, ActionIn(action="approve", expected_stage=Stage.DEPT_HEAD_REVIEW),
                db, dept_head_user)
check("после руководителя → директор", out["stage"] == Stage.DIRECTOR_REVIEW, out["stage"])

print("\n=== 2. Директор согласовал → этап ОФОРМЛЕНИЯ (не сразу HR!) ===")
out = do_action(rid, ActionIn(action="approve", expected_stage=Stage.DIRECTOR_REVIEW),
                db, director)
check("после директора → оформление (office_manager)",
      out["stage"] == Stage.OFFICE_MANAGER, out["stage"])

print("\n=== 3. Права на этапе оформления ===")
acts = available_actions(rid, db, office_manager)
check("офис-менеджер видит кнопку «Оформлено»",
      [a["action"] for a in acts["actions"]] == ["issued"], acts)
acts = available_actions(rid, db, hr)
check("HR НЕ видит кнопок на этапе оформления", acts["actions"] == [], acts)
try:
    available_actions(rid, db, director)
    check("директор НЕ имеет доступа к чужому этапу (403)", False, "исключения не было")
except HTTPException as e:
    check("директор НЕ имеет доступа к чужому этапу (403)", e.status_code == 403, e.status_code)
try:
    do_action(rid, ActionIn(action="issued", expected_stage=Stage.OFFICE_MANAGER), db, hr)
    check("HR не может нажать «Оформлено»", False, "исключения не было")
except HTTPException as e:
    check("HR не может нажать «Оформлено» (403)", e.status_code == 403, e.status_code)

print("\n=== 4. Ирина жмёт «Оформлено» → заявка в HR ===")
out = do_action(rid, ActionIn(action="issued", expected_stage=Stage.OFFICE_MANAGER),
                db, office_manager)
check("после «Оформлено» → HR", out["stage"] == Stage.HR_PROCESSING, out["stage"])
dec = [d for d in out["decisions"] if d.decision == Decision.TICKETS_ISSUED]
check("решение «Командировка оформлена» записано (от Ирины)",
      any(x.user_name and "Захарченко" in x.user_name for x in dec),
      [x.user_name for x in dec])
tl = {s.stage: s.state for s in out["timeline"]}
check("в ходе согласования этап оформления = «командировка оформлена»",
      tl.get(Stage.OFFICE_MANAGER) == "командировка оформлена", tl)

print("\n=== 5. Защита от двойного нажатия ===")
try:
    do_action(rid, ActionIn(action="issued", expected_stage=Stage.OFFICE_MANAGER),
              db, office_manager)
    check("повторное «Оформлено» отклонено", False, "исключения не было")
except HTTPException as e:
    check("повторное «Оформлено» отклонено (409)", e.status_code == 409, e.status_code)

# уборка тестовой заявки
req = db.get(Request, rid)
for d in req.decisions:
    db.delete(d)
db.query(type(req)).filter_by(id=rid).delete()
db.commit()
print(f"\n(тестовая заявка №{rid} удалена)")

print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
