# -*- coding: utf-8 -*-
"""Тесты фактических данных о брони: пересчёт лимитов, блокировка, пояснение.
Запуск: python test_booking_fact.py"""
import io, sys
from datetime import date, timedelta
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa
from app.core.config import settings
settings.ONEC_ENABLED = False

from sqlalchemy import select
from app.models.db import SessionLocal
from app.models.models import User, Role, Request, Stage, FileRecord
from app.schemas.schemas import RequestCreateIn
from app.api.requests import create_request
from app.services.booking_fact import BookingFact, apply_booking_fact, needs_fact_explanation

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()
director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
d1 = date.today() + timedelta(days=9); d2 = d1 + timedelta(days=2)
created = []

def _mk(stage=Stage.DEPT_HEAD_REVIEW):
    """Заявка «в пределах лимитов» на нужном этапе. Сотрудник — «Виноградов Алексей
    Евгеньевич» (категория management_head, спецлимит ж/д МСК↔СПб = 13 200 ₽): у категории
    staff для этого маршрута лимита по сумме нет (только по классу), поэтому для проверки
    именно денежного превышения годится категория с этим спецлимитом."""
    data = RequestCreateIn(
        employee_name="Виноградов Алексей Евгеньевич", payer="МФД",
        destination_city="Санкт-Петербург", date_start=d1, date_end=d2,
        purpose="Решение рабочих вопросов", trip_composition="билеты и отель",
        transport_type="ж/д", transport_class="купе",
        transport_cost=6000, accommodation_cost=5000)
    out = create_request(data, db, director); created.append(out["id"])
    r = db.get(Request, out["id"]); r.stage = stage; db.commit()
    return r

print("=== 1. Факт в пределах лимитов — заявка не блокируется ===")
r1 = _mk()
res = apply_booking_fact(db, r1, BookingFact(
    trip_number="7100001", destination_city="Санкт-Петербург",
    transport_type="ж/д", transport_class="купе",
    transport_cost=6200, accommodation_cost=5000)); db.commit()
check("факт применён", res["applied"] is True, res)
check("итог within", res["overall"] == "within", res)
check("не заблокировано", res["blocked"] is False, res)
check("пояснение не требуется", needs_fact_explanation(r1) is False)
check("снимок сохранён", bool(r1.booking_fact) and r1.booking_fact["fact"]["trip_number"] == "7100001")

print("=== 2. Превышение на этапе согласования — заявка встаёт ===")
r2 = _mk()
res = apply_booking_fact(db, r2, BookingFact(
    trip_number="7100002", transport_type="ж/д", transport_class="купе",
    transport_cost=25000, accommodation_cost=5000)); db.commit()
check("итог exceeded", res["overall"] == "exceeded", res)
check("заблокировано", res["blocked"] is True, res)
check("требуется пояснение", needs_fact_explanation(r2) is True)

print("=== 3. Повторный тот же факт ничего не меняет ===")
r2.fact_over_limit_comment = "Не было мест дешевле"; db.commit()
res = apply_booking_fact(db, r2, BookingFact(
    trip_number="7100002", transport_type="ж/д", transport_class="купе",
    transport_cost=25000, accommodation_cost=5000)); db.commit()
check("повтор не применён", res["applied"] is False, res)
check("пояснение НЕ сброшено", (r2.fact_over_limit_comment or "") == "Не было мест дешевле")

print("=== 4. Новый (изменившийся) факт сбрасывает пояснение ===")
res = apply_booking_fact(db, r2, BookingFact(
    trip_number="7100002", transport_type="ж/д", transport_class="купе",
    transport_cost=30000, accommodation_cost=5000)); db.commit()
check("новый факт применён", res["applied"] is True, res)
check("пояснение сброшено", not (r2.fact_over_limit_comment or ""))

print("=== 5. Превышение после согласования — фиксируем, но не блокируем ===")
r3 = _mk(stage=Stage.OFFICE_MANAGER)
res = apply_booking_fact(db, r3, BookingFact(
    trip_number="7100003", transport_type="ж/д", transport_class="купе",
    transport_cost=25000, accommodation_cost=5000)); db.commit()
check("факт применён", res["applied"] is True, res)
check("итог exceeded", res["overall"] == "exceeded", res)
check("НЕ заблокировано (уже согласовано)", res["blocked"] is False, res)

print("=== 6. На терминальном этапе факт не применяется ===")
r4 = _mk(stage=Stage.SBIS_SIGNING)
res = apply_booking_fact(db, r4, BookingFact(trip_number="7100004", transport_cost=99000)); db.commit()
check("не применён", res["applied"] is False, res)
check("снимок не появился", not r4.booking_fact)

for _id in created:
    r = db.get(Request, _id)
    if r:
        for dec in r.decisions: db.delete(dec)
        for f in db.scalars(select(FileRecord).where(FileRecord.request_id == _id)).all(): db.delete(f)
        db.delete(r)
db.commit()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
