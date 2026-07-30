# -*- coding: utf-8 -*-
"""Сквозной тест этапа «Оформление» после убора HR из цепочки (2026-07-24).

Маршрут: создание → руководитель отдела → директор → ОФОРМЛЕНИЕ (office_manager).
Дальше заявку финализирует отдельный эндпоинт (booking_finalize) — см. test_finalize.py
(Task 3). Здесь проверяем: переходы до этапа оформления и что на этом этапе НЕТ
generic-кнопок (ни у офис-менеджера, ни у HR — финализация теперь не через do_action).

Запуск (из папки backend):  python test_ticketing.py
"""
import io
import sys
from datetime import date, timedelta

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  (миграция + сиды при импорте)
from app.models.db import SessionLocal
from app.models.models import User, Stage, Request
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

print("\n=== 2. Директор согласовал → портал оформляет САМ (офис-менеджер выведен, 30.07.2026) ===")
out = do_action(rid, ActionIn(action="approve", expected_stage=Stage.DIRECTOR_REVIEW),
                db, director)
check("после директора → сразу «На подписании в СБИС», без ожидания человека",
      out["stage"] == Stage.SBIS_SIGNING, out["stage"])

from sqlalchemy import select
from app.models.models import FileRecord, Decision
req = db.get(Request, rid)
titul = db.scalars(select(FileRecord).where(FileRecord.request_id == rid,
                                            FileRecord.file_type == FileRecord.EXCEL_TITUL)).all()
check("«Титул» сформирован автоматически, из данных заявки", len(titul) == 1, titul)
kinds = {d.decision for d in req.decisions}
check("в ходе согласования отмечено оформление", Decision.TICKETS_ISSUED in kinds, kinds)
check("в ходе согласования отмечена передача в 1С/СБИС", Decision.VERIFIED in kinds, kinds)

print("\n=== 3. Кнопок ни у кого не осталось: ждать оформления больше некого ===")
for who, title in ((office_manager, "бывший офис-менеджер"), (hr, "HR")):
    acts = available_actions(rid, db, who)
    check(f"{title}: кнопок нет", acts["actions"] == [], acts)
try:
    do_action(rid, ActionIn(action="issued", expected_stage=Stage.OFFICE_MANAGER), db, office_manager)
    check("действие «issued» больше не существует (недоступно)", False, "исключения не было")
except HTTPException as e:
    check("действие «issued» больше не существует (409)", e.status_code == 409, e.status_code)

print("\n=== 4. Сбой автофинализации НЕ отменяет согласование директора ===")
# Тип (МФД/МФО) не определить → финализация падает 422 внутри. Заявка обязана
# остаться на этапе оформления, чтобы её достроили вручную, а не потерять согласование.
data2 = RequestCreateIn(
    employee_name="Несуществующий Сотрудник Справочника", payer="ИП Бордей",
    destination_city="Казань", destination_country="Россия",
    date_start=d1, date_end=d2, purpose="Решение рабочих вопросов",
    trip_composition="только билеты", transport_type="ж/д", transport_class="купе")
out2 = create_request(data2, db, director)
rid2 = out2["id"]
if out2["stage"] == Stage.DEPT_HEAD_REVIEW:
    do_action(rid2, ActionIn(action="approve", expected_stage=Stage.DEPT_HEAD_REVIEW), db, dept_head_user)
out2 = do_action(rid2, ActionIn(action="approve", expected_stage=Stage.DIRECTOR_REVIEW), db, director)
check("согласование сохранилось, заявка ждёт ручного оформления",
      out2["stage"] == Stage.OFFICE_MANAGER, out2["stage"])
check("«Титул» при сбое не появился",
      db.scalars(select(FileRecord).where(FileRecord.request_id == rid2,
                                          FileRecord.file_type == FileRecord.EXCEL_TITUL)).all() == [])

# уборка тестовых заявок
for _id in (rid, rid2):
    r = db.get(Request, _id)
    if r is None:
        continue
    for d in r.decisions:
        db.delete(d)
    for f in db.scalars(select(FileRecord).where(FileRecord.request_id == _id)).all():
        db.delete(f)
    db.delete(r)
db.commit()
print(f"\n(тестовые заявки №{rid}, №{rid2} удалены)")

print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
