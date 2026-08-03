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
    # Создаём от HR: заявка, созданная директором, теперь проходит согласование целиком
    # и оформляется сама (см. test_autoapprove.py), а здесь нужна ещё не оформленная —
    # её этап ниже выставляется вручную.
    hr_creator = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
    out = create_request(data, db, hr_creator); created.append(out["id"])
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

for _id in created:
    r = db.get(Request, _id)
    if r:
        for dec in r.decisions: db.delete(dec)
        for f in db.scalars(select(FileRecord).where(FileRecord.request_id == _id)).all(): db.delete(f)
        db.delete(r)
db.commit()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
