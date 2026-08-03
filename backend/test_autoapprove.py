# -*- coding: utf-8 -*-
"""Тесты пропуска согласования, когда заявку создал сам согласующий.
Запуск: python test_autoapprove.py"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401
from app.core.config import settings
settings.ONEC_ENABLED = False          # документ в 1С в тестах не создаём

from app.models.db import SessionLocal
from app.models.models import User, Role, Stage
from app.services.workflow import stages_to_skip, SKIP_REASONS

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()
director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
head = db.query(User).filter(User.email == "dept.head@medfarmu.ru").first()
hr = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
employee = db.query(User).filter(User.email == "test.employee@medfarmu.ru").first()

print("\n--- 1. Правило пропуска ---")
check("директор пропускает оба этапа",
      stages_to_skip(director, "Виноградов Алексей Евгеньевич")
      == [Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW])
check("директор пропускает оба этапа и когда руководителя нет",
      stages_to_skip(director, None) == [Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW])
check("руководитель пропускает свой этап, если согласующий — он сам",
      stages_to_skip(head, "Виноградов Алексей Евгеньевич") == [Stage.DEPT_HEAD_REVIEW])
check("руководитель НЕ пропускает, если согласующий — другой человек",
      stages_to_skip(head, "Антипов Степан Александрович") == [])
check("руководитель НЕ пропускает, если согласующий не определён",
      stages_to_skip(head, None) == [])
check("сравнение ФИО не ломается о регистр и пробелы",
      stages_to_skip(head, "  виноградов алексей евгеньевич ") == [Stage.DEPT_HEAD_REVIEW])
check("HR ничего не пропускает", stages_to_skip(hr, "Виноградов Алексей Евгеньевич") == [])
check("сотрудник ничего не пропускает",
      stages_to_skip(employee, "Виноградов Алексей Евгеньевич") == [])
check("пояснения заданы для обеих ролей",
      SKIP_REASONS[Role.DIRECTOR].startswith("Этап пропущен")
      and SKIP_REASONS[Role.DEPT_HEAD].startswith("Этап пропущен"))

print("\n--- 2. Сквозное поведение при создании ---")
from datetime import date, timedelta
from pathlib import Path as _P
from app.models.models import Request, Decision, AuditLog, Notification, FileRecord
from app.schemas.schemas import RequestCreateIn
from app.api.requests import create_request
from fastapi import HTTPException

d1 = date.today() + timedelta(days=12); d2 = d1 + timedelta(days=2)
created = []
# SQLite выдаёт номера удалённых заявок заново, а записи прошлых тестов по этим номерам
# могут остаться. Поэтому для каждой заявки запоминаем «водяной знак» — последние номера
# решений и писем ДО её создания, и смотрим только то, что появилось после.
marks = {}
from sqlalchemy import func

def _make(creator, employee_name, **over):
    """Заявка «в пределах лимитов»: Отдел продаж, регион, проживание 5000 при норме 6100."""
    mark = (db.query(func.max(Decision.id)).scalar() or 0,
            db.query(func.max(Notification.id)).scalar() or 0)
    fields = dict(employee_name=employee_name, payer="МФД",
                  destination_city="Казань", date_start=d1, date_end=d2,
                  purpose="Решение рабочих вопросов", trip_composition="билеты и отель",
                  transport_type="ж/д", transport_class="купе",
                  transport_cost=6000, accommodation_cost=5000)
    fields.update(over)
    out = create_request(RequestCreateIn(**fields), db, creator)
    created.append(out["id"])
    marks[out["id"]] = mark
    return db.get(Request, out["id"])

def _decisions(req):
    """Решения ТОЛЬКО на этапах согласования: после директора машина состояний
    дописывает служебные записи оформления (office_manager, sbis_signing) —
    они к согласованию отношения не имеют и в проверках только мешают."""
    return [(d.stage, d.user_name, d.decision, d.comment) for d in
            db.query(Decision).filter(Decision.request_id == req.id,
                                      Decision.id > marks[req.id][0])
              .order_by(Decision.id).all()
            if d.stage in (Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW)]

def _subjects(req):
    return [n.subject for n in db.query(Notification)
            .filter(Notification.request_id == req.id,
                    Notification.id > marks[req.id][1]).all()]

# (а) сотрудник создаёт за себя — поведение не изменилось.
# ⚠️ Штатная учётка test.employee@ («Тестовый Сотрудник») для этого НЕ годится: её ФИО нет
# в справочнике 1С, поэтому отдел не определяется и заявка и раньше шла сразу директору —
# проверка «этап руководителя на месте» на ней ничего бы не значила. Заводим временного
# сотрудника с ФИО из справочника.
from app.core.security import hash_password
real_emp = User(full_name="Мичурин Александр Петрович", email="tmp.emp@medfarmu.ru",
                role=Role.EMPLOYEE, password_hash=hash_password("test123456"))
db.add(real_emp); db.commit()
r = _make(real_emp, "Мичурин Александр Петрович")
check("сотрудник: этап прежний", r.stage == Stage.DEPT_HEAD_REVIEW, r.stage)
check("сотрудник: решений нет", _decisions(r) == [], str(_decisions(r)))

# (б) руководитель создаёт за своего подчинённого
r = _make(head, "Антипов Степан Александрович")
check("руководитель: заявка сразу у директора", r.stage == Stage.DIRECTOR_REVIEW, r.stage)
dec = _decisions(r)
check("руководитель: записано его согласование",
      len(dec) == 1 and dec[0][0] == Stage.DEPT_HEAD_REVIEW
      and dec[0][1] == head.full_name and dec[0][2] == Decision.APPROVED,
      str(dec))
check("руководитель: в решении видно, почему этап пропущен",
      dec and "создал руководитель отдела" in (dec[0][3] or ""), str(dec))
subj = _subjects(r)
check("руководителя не зовут согласовывать то, что он создал",
      not any("согласование руководителя отдела" in s for s in subj), str(subj))
check("директору письмо ушло",
      any("генерального директора" in s for s in subj), str(subj))

# (в) руководитель создаёт за подчинённого, у которого согласующий — ДРУГОЙ человек.
# Заводим временную учётку: роль руководителя, но в справочнике это рядовой сотрудник
# того же отдела — обхода согласования быть не должно.
other = User(full_name="Антипов Степан Александрович", email="tmp.head@medfarmu.ru",
             role=Role.DEPT_HEAD, password_hash=hash_password("test123456"))
db.add(other); db.commit()
r = _make(other, "Бурцева Вероника Викторовна")
check("чужой руководитель НЕ обходит согласование", r.stage == Stage.DEPT_HEAD_REVIEW, r.stage)
check("чужой руководитель: решений нет", _decisions(r) == [], str(_decisions(r)))

print("\n--- 3. Создаёт генеральный директор ---")
# (г) за сотрудника, у которого есть руководитель
r = _make(director, "Казанская Мария Олеговна")
check("директор: заявка прошла согласование целиком",
      r.stage in (Stage.SBIS_SIGNING, Stage.OFFICE_MANAGER), r.stage)
dec = _decisions(r)
check("директор: отмечены ОБА этапа", len(dec) == 2, str(dec))
check("директор: первым отмечен этап руководителя",
      dec and dec[0][0] == Stage.DEPT_HEAD_REVIEW
      and "создал генеральный директор" in (dec[0][3] or ""), str(dec))
check("директор: «Титул» сформирован",
      db.query(FileRecord).filter(FileRecord.request_id == r.id,
                                  FileRecord.file_type == FileRecord.EXCEL_TITUL).count() == 1)
subj = _subjects(r)
check("директор: заявка дошла до писем об оформлении",
      any("оформлена" in s for s in subj), str(subj))
check("директора не звали согласовывать то, что он создал",
      not any("требуется согласование" in s.lower() for s in subj), str(subj))

# (д) за сотрудника без руководителя (сам Виноградов — руководитель отдела)
r = _make(director, "Виноградов Алексей Евгеньевич")
check("директор за руководителя: заявка прошла целиком",
      r.stage in (Stage.SBIS_SIGNING, Stage.OFFICE_MANAGER), r.stage)
check("директор за руководителя: решение одно (этапа руководителя не было)",
      len(_decisions(r)) == 1, str(_decisions(r)))

# (е) за себя. ⚠️ ФИО берём из СПРАВОЧНИКА 1С («Бордей Николай Сергеевич»), а не из учётки
# портала («Бордей Николай»): по короткому имени сотрудник в справочнике не находится,
# и категория молча становится «staff» — тогда лимиты проверяются, хотя не должны.
r = _make(director, "Бордей Николай Сергеевич")
check("директор за себя: заявка прошла целиком",
      r.stage in (Stage.SBIS_SIGNING, Stage.OFFICE_MANAGER), r.stage)
check("директор за себя: лимиты не проверяются",
      (r.limit_result or {}).get("overall") == "not_checked",
      str((r.limit_result or {}).get("overall")))

print("\n--- 4. Чего пропуск НЕ отменяет ---")
# (ж) HR создаёт — цепочка полная
r = _make(hr, "Мичурин Александр Петрович")
check("HR: цепочка полная", r.stage == Stage.DEPT_HEAD_REVIEW, r.stage)
check("HR: решений нет", _decisions(r) == [], str(_decisions(r)))

# (з) превышение лимитов у директора-создателя без комментария — отказ
before = db.query(Request).count()
try:
    _make(director, "Сибиряков Анатолий Геннадьевич", accommodation_cost=99000)
    passed = False
except HTTPException as exc:
    passed = exc.status_code == 422
check("превышение без комментария не проходит и у директора", passed)
check("отказанная заявка не создана", db.query(Request).count() == before)

# --- уборка: заявки, файлы и все связанные записи ---
db.rollback()
for rid in created:
    for rec in db.query(FileRecord).filter(FileRecord.request_id == rid).all():
        _P(rec.path).unlink(missing_ok=True); db.delete(rec)
    for model in (Decision, AuditLog, Notification):
        db.query(model).filter(model.request_id == rid).delete()
    req = db.get(Request, rid)
    if req is not None: db.delete(req)
db.query(User).filter(User.email.in_(["tmp.head@medfarmu.ru", "tmp.emp@medfarmu.ru"])).delete(
    synchronize_session=False)
db.commit()
print(f"(тестовые заявки удалены: {created})")

print(f"\nИТОГО: OK: {ok}, FAIL: {fail}")
sys.exit(1 if fail else 0)
