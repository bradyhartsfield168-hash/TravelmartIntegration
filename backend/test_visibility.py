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

print("\n=== Интеграция: список и карточка через API ===")
from app.api.requests import list_requests, get_request, create_request, do_action
from app.schemas.schemas import RequestCreateIn, ActionIn
from fastapi import HTTPException

# Директор создаёт 2 заявки: одну на сотрудника отдела Виноградова, одну на чужого
created = []
data_a = RequestCreateIn(employee_name="Антипов Степан Александрович", payer="МФД",
    employee_email="antipov@medfarmu.ru", destination_city="Санкт-Петербург",
    date_start=d1, date_end=d2, purpose="Решение рабочих вопросов",
    trip_composition="билеты и отель", transport_type="ж/д", transport_class="купе",
    accommodation_cost=5000)
dir_user = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
hr_user = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
# Автор заявки — офис-менеджер, а не HR и не директор. Директор не годится: заявка,
# созданная им, теперь проходит согласование целиком (см. test_autoapprove.py). HR тоже
# не годится: ниже проверяется, что HR НЕ получает ссылку перехода по ЧУЖОЙ заявке,
# а у автора это право есть — проверка стала бы фиктивной.
om_user = db.query(User).filter(User.email == "irina.yudina@medfarmu.ru").first()
oa = create_request(data_a, db, om_user); created.append(oa["id"])

# Пользователь-руководитель с ФИО из справочника (чтобы отдел определился)
head_user = db.query(User).filter(User.full_name == "Виноградов Алексей Евгеньевич").first()
if head_user is None:
    from app.core.security import hash_password
    head_user = User(full_name="Виноградов Алексей Евгеньевич", email="vino.head@medfarmu.ru",
                     role=Role.DEPT_HEAD, password_hash=hash_password("x"))
    db.add(head_user); db.commit(); db.refresh(head_user)

lst_hr = list_requests(db, hr_user)
check("HR видит созданную заявку", any(r["id"] == oa["id"] for r in lst_hr))
row = next(r for r in lst_hr if r["id"] == oa["id"])
check("в списке есть поле department", "department" in row)
check("в списке есть is_mine/in_my_queue", "is_mine" in row and "in_my_queue" in row)

lst_head = list_requests(db, head_user)
check("руководитель видит заявку своего отдела", any(r["id"] == oa["id"] for r in lst_head))
row_h = next(r for r in lst_head if r["id"] == oa["id"])
check("для руководителя заявка отдела на его этапе — в очереди", row_h["in_my_queue"] is True)

# Сотрудник-чужак не видит и получает 403 на карточке
stranger = db.query(User).filter(User.email == "irina.yudina@medfarmu.ru").first()  # офис-менеджер видит всё
# возьмём роль employee: используем staff-пользователя не из этой заявки
alien = User(full_name="Посторонний Человек", email="alien@medfarmu.ru", role=Role.EMPLOYEE,
             password_hash="x")
db.add(alien); db.commit(); db.refresh(alien)
lst_alien = list_requests(db, alien)
check("посторонний сотрудник не видит чужую в списке", all(r["id"] != oa["id"] for r in lst_alien))
try:
    get_request(oa["id"], db, alien)
    check("посторонний НЕ открывает чужую карточку", False, "не было исключения")
except HTTPException as e:
    check("посторонний получает 403 на чужой карточке", e.status_code == 403, e.status_code)

# Действие возвращает деталь даже если после перехода заявка вне охвата актора
# (директор согласует свою очередь → портал сам оформляет и уводит заявку
# на «Подписание в СБИС»; ответ не должен упасть 403)
oa2 = create_request(data_a, db, hr_user); created.append(oa2["id"])
do_action(oa2["id"], ActionIn(action="approve", expected_stage=Stage.DEPT_HEAD_REVIEW), db, head_user)
res = do_action(oa2["id"], ActionIn(action="approve", expected_stage=Stage.DIRECTOR_REVIEW), db, dir_user)
check("после действия директора ответ отдаётся (не 403)", res["stage"] == Stage.SBIS_SIGNING, res["stage"])

print("\n=== Под-ресурсы чужой заявки закрыты ===")
from app.api.requests import get_audit, get_notifications, available_actions, provider_link
from app.api.files import list_files
for fn_name, fn in [("журнал действий", get_audit), ("журнал писем", get_notifications),
                    ("кнопки", available_actions), ("файлы", list_files),
                    ("переход к поставщику", provider_link)]:
    try:
        fn(oa["id"], db, alien)
        check(f"посторонний НЕ получает {fn_name} чужой заявки", False, "не было исключения")
    except HTTPException as e:
        check(f"посторонний → 403 на {fn_name}", e.status_code == 403, e.status_code)

# Ссылка перехода логинит открывшего у поставщика ПОД ПОЧТОЙ командируемого, поэтому
# охвата «вижу заявку» здесь мало: HR/администратор/офис-менеджер видят все заявки.
# Право на переход — только у командируемого и у автора заявки.
try:
    provider_link(oa["id"], db, hr_user)
    check("HR не получает ссылку перехода по чужой заявке", False, "не было исключения")
except HTTPException as e:
    check("HR → 403 на переход к поставщику по чужой заявке", e.status_code == 403, e.status_code)

# Уборка. Файлы удаляем ВМЕСТЕ с заявкой: согласование директора теперь само
# формирует «Титул», а номера удалённых заявок SQLite выдаёт заново — оставленная
# запись файла прицепилась бы к следующей заявке с тем же номером.
from app.models.models import Request as _R, FileRecord as _F
from sqlalchemy import select as _select
for _id in created:
    r = db.get(_R, _id)
    if r:
        for d in r.decisions: db.delete(d)
        for f in db.scalars(_select(_F).where(_F.request_id == _id)).all(): db.delete(f)
        db.delete(r)
db.delete(alien); db.commit()

db.close()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
