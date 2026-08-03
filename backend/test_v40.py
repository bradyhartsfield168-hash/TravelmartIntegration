# -*- coding: utf-8 -*-
"""Сквозной тест цепочки ТЗ v4.0: руководитель отдела + автопроверка лимитов.
Работает на уровне сервисов/функций API (без HTTP-сервера).

Запуск (из папки backend):  python test_v40.py
"""
import sys
from datetime import date, timedelta

import app.main  # noqa: F401  (миграция + сиды при импорте)
from app.models.db import SessionLocal
from app.models.models import User, Request, Stage, Decision, Employee
from app.schemas.schemas import RequestCreateIn, ActionIn
from app.api.requests import create_request, do_action
from app.services.limits import check_limits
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

d1 = date.today() + timedelta(days=5)
d2 = d1 + timedelta(days=2)

created_ids = []  # id всех созданных заявок — для уборки в конце


print("\n=== 1. Автопроверка лимитов (движок) ===")
r = check_limits(db, category=Employee.CAT_STAFF, destination_city="Санкт-Петербург",
                 transport_type="ж/д", transport_class="СВ", accommodation_cost=5000)
check("staff + СВ = превышение класса", r["overall"] == "exceeded", r["overall"])
r = check_limits(db, category=Employee.CAT_STAFF, destination_city="Санкт-Петербург",
                 transport_type="ж/д", transport_class="купе", accommodation_cost=5000)
check("staff + купе + проживание 5000 в СПб(регион, лимит 6100) = в пределах",
      r["overall"] == "within", r["overall"])
r = check_limits(db, category=Employee.CAT_STAFF, destination_city="Москва",
                 transport_type="ж/д", transport_class="купе", accommodation_cost=9000)
check("staff + проживание 9000 в Москве (лимит 7600) = превышение",
      r["overall"] == "exceeded", r["overall"])
r = check_limits(db, category=Employee.CAT_GENDIR, destination_city="Москва",
                 transport_type="авиа", transport_class="бизнес", accommodation_cost=99999)
check("ген. директор = не проверяется", r["overall"] == "not_checked", r["overall"])
r = check_limits(db, category=Employee.CAT_LEAD, destination_city="Санкт-Петербург",
                 transport_type="ж/д", transport_class="купе", transport_cost=12000)
check("ведущий менеджер, ж/д МСК-СПб 12000 (лимит 11000) = превышение",
      r["overall"] == "exceeded", r["overall"])
r = check_limits(db, category=Employee.CAT_MANAGEMENT, destination_city="Санкт-Петербург",
                 transport_type="ж/д", transport_class="купе", transport_cost=12000)
check("руководство, ж/д МСК-СПб 12000 (лимит 13200) = в пределах",
      r["overall"] == "within", r["overall"])


print("\n=== 2. Создание заявки: рядовой сотрудник → руководитель отдела ===")
data = RequestCreateIn(
    employee_name="Антипов Степан Александрович", payer="МФД",
    destination_city="Санкт-Петербург", destination_country="Россия",
    date_start=d1, date_end=d2, purpose="Решение рабочих вопросов",
    trip_composition="билеты и отель", transport_type="ж/д",
    transport_class="купе", accommodation_cost=5000)
out = create_request(data, db, director)
req1_id = out["id"]
created_ids.append(req1_id)
check("этап = руководитель отдела", out["stage"] == Stage.DEPT_HEAD_REVIEW, out["stage"])
check("руководитель определён = Виноградов",
      out["dept_head_name"] == "Виноградов Алексей Евгеньевич", out["dept_head_name"])
check("лимиты = в пределах", out["limit_result"]["overall"] == "within",
      out["limit_result"]["overall"])


print("\n=== 3. Создание заявки: сам руководитель отдела → сразу директор ===")
data = RequestCreateIn(
    employee_name="Виноградов Алексей Евгеньевич", payer="МФД",
    destination_city="Казань", date_start=d1, date_end=d2,
    purpose="Обучение", transport_type="авиа", transport_class="эконом",
    accommodation_cost=6000)
out = create_request(data, db, director)
created_ids.append(out["id"])
check("этап = сразу директор (руководитель отдела)",
      out["stage"] == Stage.DIRECTOR_REVIEW, out["stage"])


print("\n=== 4. Превышение лимитов требует комментарий сотрудника ===")
data = RequestCreateIn(
    employee_name="Антипов Степан Александрович", payer="МФД",
    destination_city="Санкт-Петербург", date_start=d1, date_end=d2,
    purpose="Встреча с партнёрами", transport_type="ж/д", transport_class="СВ",
    accommodation_cost=5000)  # СВ для staff = превышение
try:
    create_request(data, db, director)
    check("без комментария при превышении — отклонено", False, "исключения не было")
except HTTPException as e:
    check("без комментария при превышении — отклонено (422)", e.status_code == 422, e.status_code)
# теперь с комментарием
data.over_limit_comment = "Не было мест в купе, согласовано устно с директором"
out = create_request(data, db, director)
created_ids.append(out["id"])
check("с комментарием — заявка создана", out["id"] is not None)
check("снимок лимитов = превышение", out["limit_result"]["overall"] == "exceeded",
      out["limit_result"]["overall"])
check("комментарий к превышению сохранён", bool(out["over_limit_comment"]))


print("\n=== 5. Прохождение цепочки: руководитель → директор → оформление ===")
# руководитель отдела согласует заявку №1
out = do_action(req1_id, ActionIn(action="approve", expected_stage=Stage.DEPT_HEAD_REVIEW),
                db, dept_head_user)
check("после согласования руководителя → директор",
      out["stage"] == Stage.DIRECTOR_REVIEW, out["stage"])
# руководитель не может согласовать на этапе директора
try:
    do_action(req1_id, ActionIn(action="approve", expected_stage=Stage.DIRECTOR_REVIEW),
              db, dept_head_user)
    check("руководитель НЕ может решать за директора", False, "исключения не было")
except HTTPException as e:
    check("руководитель НЕ может решать за директора (403)", e.status_code == 403, e.status_code)
# директор согласует → этап оформления (офис-менеджер); дальше заявку финализирует
# отдельный эндпоинт (booking_finalize, Task 3) — здесь этап HR из цепочки убран.
out = do_action(req1_id, ActionIn(action="approve", expected_stage=Stage.DIRECTOR_REVIEW),
                db, director)
check("после согласования директора → сразу «На подписании в СБИС» (портал оформляет сам)",
      out["stage"] == Stage.SBIS_SIGNING, out["stage"])


print("\n=== 6. Возврат директором → руководителю отдела ===")
data = RequestCreateIn(
    employee_name="Бурцева Вероника Викторовна", payer="МФД",
    destination_city="Сочи", date_start=d1, date_end=d2, purpose="Обучение",
    transport_type="авиа", transport_class="эконом", accommodation_cost=5000)
out = create_request(data, db, director)
rid = out["id"]
created_ids.append(rid)
head_stage = out["stage"]
do_action(rid, ActionIn(action="approve", expected_stage=head_stage), db, dept_head_user)
out = do_action(rid, ActionIn(action="return", comment="Перенесите на след. неделю",
                              expected_stage=Stage.DIRECTOR_REVIEW), db, director)
check("возврат директором → снова к руководителю отдела",
      out["stage"] == Stage.DEPT_HEAD_REVIEW, out["stage"])
check("пометка «возвращена директором»", out["returned_by_director"] is True)

# Уборка: заявки, их решения И файлы. Файлы обязательно: согласование директора
# теперь само формирует «Титул», а номера удалённых заявок SQLite выдаёт заново —
# оставленная запись файла прицепилась бы к следующей заявке с тем же номером.
from app.models.models import FileRecord as _F
from sqlalchemy import select as _select
for _id in created_ids:
    req = db.get(Request, _id)
    if req is None:
        continue
    for d in req.decisions:
        db.delete(d)
    for f in db.scalars(_select(_F).where(_F.request_id == _id)).all():
        db.delete(f)
    db.query(Request).filter_by(id=_id).delete()
db.commit()
print(f"\n(тестовые заявки удалены: {created_ids})")

db.close()
print(f"\n===== ИТОГ: {ok} OK, {fail} FAIL =====")
sys.exit(1 if fail else 0)
