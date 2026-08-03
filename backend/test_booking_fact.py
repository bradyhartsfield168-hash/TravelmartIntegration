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
# Заявки заводим от HR: заявка, созданная директором, теперь проходит согласование
# целиком и сразу оформляется (см. test_autoapprove.py) — здесь нужна обычная,
# ещё не согласованная заявка.
creator = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
d1 = date.today() + timedelta(days=9); d2 = d1 + timedelta(days=2)
created = []

def _mk(stage=Stage.DEPT_HEAD_REVIEW, employee_name="Виноградов Алексей Евгеньевич",
       transport_class="купе"):
    """Заявка «в пределах лимитов» на нужном этапе. По умолчанию сотрудник — «Виноградов
    Алексей Евгеньевич» (категория management_head, спецлимит ж/д МСК↔СПб = 13 200 ₽) —
    так проверяем денежное превышение. Для проверки доступа к add_fact_comment (блоки 7-9)
    нужен ДРУГОЙ человек, не совпадающий с руководителем: «Антипов Степан Александрович»
    (тот же отдел, категория staff — у неё лимита по сумме на МСК↔СПб нет, только по классу,
    поэтому превышение вызывается transport_class="СВ", см. проверку в блоке 7)."""
    data = RequestCreateIn(
        employee_name=employee_name, payer="МФД",
        destination_city="Санкт-Петербург", date_start=d1, date_end=d2,
        purpose="Решение рабочих вопросов", trip_composition="билеты и отель",
        transport_type="ж/д", transport_class=transport_class,
        transport_cost=6000, accommodation_cost=5000)
    out = create_request(data, db, creator); created.append(out["id"])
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

print("=== 7. Блокировка согласования и пояснение через эндпоинт ===")
from fastapi import HTTPException as _HTTPExc
from app.services.workflow import perform_action, WorkflowError
from app.api.requests import add_fact_comment
from app.schemas.schemas import FactCommentIn
from app.services.limits import check_limits

# Командируемый и его руководитель здесь ДОЛЖНЫ быть разными людьми — иначе
# is_traveler(head, req) истинна сама по себе, и ветка доступа «руководитель/директор»
# в add_fact_comment фактически не проверяется. Берём «Антипов Степан Александрович» —
# тот же отдел, что у «Виноградов Алексей Евгеньевич» (см. test_module3.py). У его
# категории (staff) лимита по СУММЕ на ж/д МСК↔СПб нет — только по КЛАССУ (не выше
# «купе»), поэтому превышение вызываем transport_class="СВ". Проверяем это фактом:
premise = check_limits(db, category="staff", destination_city="Санкт-Петербург",
                       transport_type="ж/д", transport_class="СВ",
                       transport_cost=6000, accommodation_cost=5000)
check("предпосылка: класс СВ у staff даёт exceeded", premise["overall"] == "exceeded", premise)

# Руководитель отдела, привязанный по ФИО к тому же отделу, что и Виноградов
# (see test_module3.py/test_visibility.py) — иначе add_fact_comment отклонит по охвату
# видимости (visibility.py): «первый попавшийся» dept_head-аккаунт из seed.py
# («Руководитель отдела (тест)») не найден в справочнике сотрудников и не имеет отдела.
head = db.query(User).filter(User.full_name == "Виноградов Алексей Евгеньевич").first()
if head is None:
    from app.core.security import hash_password
    head = User(full_name="Виноградов Алексей Евгеньевич", email="vino.head@medfarmu.ru",
               role=Role.DEPT_HEAD, password_hash=hash_password("x"))
    db.add(head); db.commit(); db.refresh(head)
r5 = _mk(employee_name="Антипов Степан Александрович")
apply_booking_fact(db, r5, BookingFact(
    trip_number="7100005", transport_type="ж/д", transport_class="СВ",
    transport_cost=6000, accommodation_cost=5000)); db.commit()

try:
    perform_action(db, r5, head, "approve", None, None); db.commit()
    check("согласование заблокировано", False, "исключения не было")
except WorkflowError as exc:
    check("согласование заблокировано (409)", exc.status_code == 409, exc.status_code)

try:
    add_fact_comment(r5.id, FactCommentIn(comment="   "), db, head)
    check("пустое пояснение отклонено", False, "исключения не было")
except _HTTPExc as exc:
    check("пустое пояснение отклонено (422)", exc.status_code == 422, exc.status_code)

# Посторонний (не командируемый, не его руководитель, не директор) — доступа нет.
outsider = db.query(User).filter(User.role.in_((Role.HR, Role.OFFICE_MANAGER))).first()
try:
    add_fact_comment(r5.id, FactCommentIn(comment="я тут ни при чём"), db, outsider)
    check("посторонний отклонён", False, "исключения не было")
except _HTTPExc as exc:
    check("посторонний отклонён (403)", exc.status_code == 403, exc.status_code)

out = add_fact_comment(r5.id, FactCommentIn(comment="Дешевле мест не было, поездка срочная"),
                       db, head)
check("пояснение сохранено (руководитель)", out["ok"] is True and not out["needs_fact_explanation"], out)

r5 = db.get(Request, r5.id)
perform_action(db, r5, head, "approve", None, None); db.commit()
check("после пояснения согласование прошло", r5.stage == Stage.DIRECTOR_REVIEW, r5.stage)

# Директор — не командируемый, не руководитель отдела, но допущен на ЛЮБОМ этапе
# (в т.ч. dept_head_review — именно этот случай раньше отклонял _require_view).
r5b = _mk(employee_name="Антипов Степан Александрович")
apply_booking_fact(db, r5b, BookingFact(
    trip_number="7100005b", transport_type="ж/д", transport_class="СВ",
    transport_cost=6000, accommodation_cost=5000)); db.commit()
check("заявка директора на этапе руководителя отдела", r5b.stage == Stage.DEPT_HEAD_REVIEW, r5b.stage)
out = add_fact_comment(r5b.id, FactCommentIn(comment="Директор подтверждает превышение"),
                       db, director)
check("пояснение сохранено (директор, чужой этап)",
     out["ok"] is True and not out["needs_fact_explanation"], out)

print("=== 8. Пояснение без превышения отклоняется ===")
r6 = _mk(employee_name="Антипов Степан Александрович")
try:
    add_fact_comment(r6.id, FactCommentIn(comment="просто так"), db, head)
    check("пояснение без превышения отклонено", False, "исключения не было")
except _HTTPExc as exc:
    check("пояснение без превышения отклонено (409)", exc.status_code == 409, exc.status_code)

print("=== 9. Отказ работает даже при непоясненном превышении ===")
r7 = _mk(employee_name="Антипов Степан Александрович")
apply_booking_fact(db, r7, BookingFact(
    trip_number="7100007", transport_type="ж/д", transport_class="СВ",
    transport_cost=6000, accommodation_cost=5000)); db.commit()
perform_action(db, r7, head, "reject", "Поездка отменена", None); db.commit()
check("отказ прошёл несмотря на превышение", r7.stage == Stage.REJECTED, r7.stage)

print("=== 10. Финализация оформления записывает факт ===")
from app.services.booking_finalize import BookingData, finalize_from_booking
r8 = _mk(stage=Stage.OFFICE_MANAGER)
finalize_from_booking(db, r8, BookingData(
    passenger="Антипов Степан Александрович", date_departure=d1, date_arrival=d2,
    destination_city="Санкт-Петербург", trip_number="7100008",
    transport_cost=25000), ticket_pdfs=None); db.commit()
check("факт записан при финализации", bool(r8.booking_fact), r8.booking_fact)
check("лимиты пересчитаны на факте",
      (r8.booking_fact or {}).get("limit_result", {}).get("overall") == "exceeded",
      (r8.booking_fact or {}).get("limit_result", {}).get("overall"))
check("финализация не остановлена", r8.stage == Stage.SBIS_SIGNING, r8.stage)
check("завершённая заявка пояснения не требует", needs_fact_explanation(r8) is False, r8.stage)

for _id in created:
    r = db.get(Request, _id)
    if r:
        for dec in r.decisions: db.delete(dec)
        for f in db.scalars(select(FileRecord).where(FileRecord.request_id == _id)).all(): db.delete(f)
        db.delete(r)
db.commit()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
