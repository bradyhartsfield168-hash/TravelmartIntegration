# Пропуск согласования, когда заявку создал сам согласующий — план работ

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** заявка, созданная руководителем отдела за своего подчинённого, минует этап руководителя; заявка, созданная генеральным директором, минует оба согласования и сразу оформляется.

**Architecture:** правило «сколько этапов пропустить» живёт одной функцией в `services/workflow.py`. Сам пропуск делается не отдельной веткой кода, а вызовом уже существующей машины состояний: после создания заявки портал выполняет за создателя то же действие «Согласовать», которое тот нажал бы руками. Письма, записи решений, оформление и защиты остаются прежними.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, SQLite.

**Спека:** `docs/superpowers/specs/2026-08-03-autoapprove-by-creator-design.md`.

## Global Constraints

- Комментарии в коде и тексты интерфейса — **на русском**.
- Тесты — **отдельные скрипты со счётчиком OK/FAIL, не pytest**. Новый скрипт: `backend/test_autoapprove.py`.
- Запуск тестов (обязателен `PYTHONIOENCODING=utf-8`):
  ```powershell
  Set-Location C:\TravelmartIntegration\backend
  $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
  & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_autoapprove.py
  ```
- **Машина состояний (`workflow.perform_action`) — единственное место, где разрешены переходы между этапами** (правило CLAUDE.md). Новый код не двигает `req.stage` сам, кроме выбора СТАРТОВОГО этапа при создании.
- Тексты пояснений — дословно: «Этап пропущен — заявку создал руководитель отдела.» и «Этап пропущен — заявку создал генеральный директор.»
- Сравнение ФИО — только через `services/employees.py::normalize_name` (в SQLite `lower()` не работает с кириллицей).
- Ветка работы: `feature/autoapprove-by-creator` от текущей `feature/ad-sso`.
- Коммит на задачу, тексты коммитов на русском.

**Данные тестовой базы, на которые опирается план** (проверено 03.08.2026):

| Учётка | Роль | ФИО |
|---|---|---|
| `dept.head@medfarmu.ru` | dept_head | Виноградов Алексей Евгеньевич |
| `nikolay.bordey@medfarmu.ru` | director | Бордей Николай |
| `hr@medfarmu.ru` | hr | HR-отдел |
| `test.employee@medfarmu.ru` | employee | Тестовый Сотрудник |

Отдел Виноградова — «Отдел продаж»; его подчинённые в справочнике: Антипов Степан Александрович, Бурцева Вероника Викторовна, Казанская Мария Олеговна и другие (все `staff`, согласующий — Виноградов). Сам Виноградов — `management_head`, согласующего у него нет (заявка идёт сразу директору).

---

### Task 0: Ветка и базовый прогон

- [ ] **Шаг 1: создать ветку**

```bash
cd /c/TravelmartIntegration
git checkout -b feature/autoapprove-by-creator
```

- [ ] **Шаг 2: убедиться, что затрагиваемые тесты зелёные ДО начала**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
foreach ($t in 'test_v40','test_module5','test_visibility','test_ticketing') {
  Write-Host "== $t"; & '.\.venv\Scripts\python.exe' "$t.py" | Select-Object -Last 2
}
```

Ожидается: у всех `FAIL: 0`. Если что-то уже красное — остановиться и разобраться.

---

### Task 1: Правило «сколько этапов пропустить»

**Files:**
- Modify: `backend/app/services/workflow.py` (после `STAGE_ROLES`, ~строка 49)
- Test: `backend/test_autoapprove.py` (создать)

**Interfaces:**
- Produces: `workflow.stages_to_skip(user: User, dept_head_name: str | None) -> list[str]`, `workflow.SKIP_REASONS: dict[str, str]`.

- [ ] **Шаг 1: написать падающий тест**

Создать `backend/test_autoapprove.py`:

```python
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

print(f"\nИТОГО: OK: {ok}, FAIL: {fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
& '.\.venv\Scripts\python.exe' test_autoapprove.py
```

Ожидается: `ImportError: cannot import name 'stages_to_skip' from 'app.services.workflow'`.

- [ ] **Шаг 3: написать правило**

В `backend/app/services/workflow.py` сразу после словаря `STAGE_ROLES` (строка 49) добавить:

```python
# Пояснение, которое попадает в решение, письмо и журнал при пропуске этапа.
SKIP_REASONS = {
    Role.DIRECTOR: "Этап пропущен — заявку создал генеральный директор.",
    Role.DEPT_HEAD: "Этап пропущен — заявку создал руководитель отдела.",
}


def stages_to_skip(user: User, dept_head_name: str | None) -> list[str]:
    """Какие этапы согласования не нужны, потому что их согласующий сам создал заявку.

    Генеральный директор — последняя инстанция: его заявка не нуждается ни в чьём
    согласии, поэтому пропускаются оба этапа (даже если руководителя у сотрудника нет —
    лишний код на этот случай не нужен, этапа всё равно не будет в цепочке).

    Руководитель отдела пропускает свой этап, только если согласующим для ЭТОГО
    сотрудника портал определил его самого. Проверять одну лишь роль нельзя: в отделе
    бывает несколько руководителей (а с переходом прав на группы домена их станет
    больше), и тогда любой из них обходил бы согласование, просто создав заявку.
    """
    from app.services.employees import normalize_name

    if user.role == Role.DIRECTOR:
        return [Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW]
    if (user.role == Role.DEPT_HEAD and dept_head_name
            and normalize_name(dept_head_name) == normalize_name(user.full_name)):
        return [Stage.DEPT_HEAD_REVIEW]
    return []
```

- [ ] **Шаг 4: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_autoapprove.py
```

Ожидается: `ИТОГО: OK: 9, FAIL: 0`.

- [ ] **Шаг 5: коммит**

```bash
git add backend/app/services/workflow.py backend/test_autoapprove.py
git commit -m "feat(согласование): правило пропуска этапа, когда заявку создал сам согласующий"
```

---

### Task 2: Пропуск при создании заявки

**Files:**
- Modify: `backend/app/api/requests.py:207-248` (блок «Руководитель отдела и стартовый этап» и далее до `return`)
- Test: `backend/test_autoapprove.py` (дописать блоки 2–4)

**Interfaces:**
- Consumes: `workflow.stages_to_skip(user, dept_head_name) -> list[str]`, `workflow.SKIP_REASONS` (Task 1), существующий `workflow.perform_action(db, req, user, action, comment, expected_stage)`.
- Produces: поведение `POST /api/requests` — стартовый этап и автосогласование.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_autoapprove.py` перед строкой `print(f"\nИТОГО...")`:

```python
print("\n--- 2. Сквозное поведение при создании ---")
from datetime import date, timedelta
from pathlib import Path as _P
from app.models.models import Request, Decision, AuditLog, Notification, FileRecord
from app.schemas.schemas import RequestCreateIn
from app.api.requests import create_request
from fastapi import HTTPException

d1 = date.today() + timedelta(days=12); d2 = d1 + timedelta(days=2)
created = []

def _make(creator, employee_name, **over):
    """Заявка «в пределах лимитов»: Отдел продаж, регион, проживание 5000 при норме 6100."""
    fields = dict(employee_name=employee_name, payer="МФД",
                  destination_city="Казань", date_start=d1, date_end=d2,
                  purpose="Решение рабочих вопросов", trip_composition="билеты и отель",
                  transport_type="ж/д", transport_class="купе",
                  transport_cost=6000, accommodation_cost=5000)
    fields.update(over)
    out = create_request(RequestCreateIn(**fields), db, creator)
    created.append(out["id"])
    return db.get(Request, out["id"])

def _decisions(req):
    return [(d.stage, d.user_name, d.decision, d.comment) for d in
            db.query(Decision).filter(Decision.request_id == req.id)
              .order_by(Decision.id).all()]

def _subjects(req):
    return [n.subject for n in db.query(Notification)
            .filter(Notification.request_id == req.id).all()]

# (а) сотрудник создаёт за себя — поведение не изменилось
r = _make(employee, "Тестовый Сотрудник")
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
from app.core.security import hash_password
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
check("директор: сотруднику ушло письмо о согласовании",
      any("согласована" in s for s in _subjects(r)), str(_subjects(r)))

# (д) за сотрудника без руководителя (сам Виноградов — руководитель отдела)
r = _make(director, "Виноградов Алексей Евгеньевич")
check("директор за руководителя: заявка прошла целиком",
      r.stage in (Stage.SBIS_SIGNING, Stage.OFFICE_MANAGER), r.stage)
check("директор за руководителя: решение одно (этапа руководителя не было)",
      len(_decisions(r)) == 1, str(_decisions(r)))

# (е) за себя
r = _make(director, "Бордей Николай")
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
db.query(User).filter(User.email == "tmp.head@medfarmu.ru").delete()
db.commit()
print(f"(тестовые заявки удалены: {created})")
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
& '.\.venv\Scripts\python.exe' test_autoapprove.py
```

Ожидается: блок 2 красный — `[FAIL] руководитель: заявка сразу у директора dept_head_review`.

- [ ] **Шаг 3: пропуск при создании**

В `backend/app/api/requests.py` заменить блок со строки 207 (`# --- Руководитель отдела и стартовый этап ---`) по строку 248 (`return _request_out(req)`) на:

```python
    # --- Руководитель отдела и стартовый этап ---
    head = resolve_dept_head(db, employee) if employee else None
    dept_head_name = head.full_name if head else None
    dept_head_email = None
    if head:
        head_user = find_user_by_name(db, head.full_name)
        dept_head_email = head_user.email if head_user else None

    start_stage = Stage.DEPT_HEAD_REVIEW if head else Stage.DIRECTOR_REVIEW

    # Этапы, которые не нужны: их согласующий сам создал эту заявку (правило —
    # в services/workflow.py, одно место на весь портал).
    from app.services.workflow import stages_to_skip, SKIP_REASONS, perform_action
    skip = stages_to_skip(user, dept_head_name)
    skip_reason = SKIP_REASONS.get(user.role) if skip else None
    # Директор пропускает и этап руководителя — заявка стартует сразу с его этапа.
    skipped_head_stage = bool(skip) and start_stage == Stage.DEPT_HEAD_REVIEW \
        and Stage.DIRECTOR_REVIEW in skip
    if skipped_head_stage:
        start_stage = Stage.DIRECTOR_REVIEW

    req = Request(
        **data.model_dump(exclude={"over_limit_comment", "employee_name", "employee_email"}),
        employee_name=traveler_name, employee_email=traveler_email,
        created_by=user.id, stage=start_stage,
        employee_id=employee.id if employee else None,
        dept_head_name=dept_head_name, dept_head_email=dept_head_email,
        over_limit_comment=over_comment, limit_result=limit_result,
    )
    db.add(req)
    db.flush()

    if skipped_head_stage:
        # Пропущенный этап отмечаем решением, а не пустотой: иначе в «Ходе согласования»
        # будет дыра, и через полгода не понять, кто взял ответственность.
        db.add(Decision(request_id=req.id, stage=Stage.DEPT_HEAD_REVIEW, user_id=user.id,
                        user_name=user.full_name, decision=Decision.APPROVED,
                        comment=skip_reason))

    if skip:
        # Письмо «требуется ваше согласование» не шлём: звать человека, который только
        # что сам создал заявку, незачем. Нужные письма отправит машина состояний ниже.
        pass
    elif head:
        who = f" ({dept_head_name})" if dept_head_name else ""
        notify_stage(db, req, "dept_head",
                     f"Новая заявка №{req.id}: требуется согласование руководителя отдела",
                     f"Сотрудник {req.employee_name} создал заявку на командировку — требуется "
                     f"ваше согласование как руководителя отдела{who}. Проверьте данные заявки.")
    else:
        # Руководитель не определён — сразу директору, с пояснением почему.
        reason = ("сотрудник сам является руководителем отдела или генеральным директором"
                  if employee else "сотрудник не найден в справочнике — отдел не определён")
        notify_stage(db, req, "director",
                     f"Новая заявка №{req.id}: требуется согласование генерального директора",
                     f"Создана заявка на командировку. Этап руководителя отдела пропущен "
                     f"({reason}). Требуется ваше решение.")
    log_action(db, "Создание заявки",
               f"{req.employee_name} → {req.destination_city}; "
               f"лимиты: {limit_result.get('overall')}; "
               f"руководитель: {dept_head_name or 'не определён'}", req.id, user)

    if skip:
        # Выполняем за создателя то же действие, которое он нажал бы руками. Идём через
        # машину состояний — иначе появился бы второй путь провести заявку мимо правил.
        try:
            perform_action(db, req, user, "approve", skip_reason, None)
        except Exception as exc:  # noqa: BLE001 — автоматика не должна терять заявку
            logging.getLogger("portal.requests").exception(
                "Автосогласование заявки %s создателем не выполнено", req.id)
            log_action(db, "Автосогласование не выполнено",
                       f"{type(exc).__name__}: {exc}. Заявку нужно согласовать вручную.",
                       req.id, user)

    db.commit()
    db.refresh(req)
    return _request_out(req)
```

- [ ] **Шаг 4: добавить недостающие импорты**

В шапке `backend/app/api/requests.py` проверить, что есть `import logging` и что `Decision` импортирован из моделей:

```powershell
Select-String -Path C:\TravelmartIntegration\backend\app\api\requests.py -Pattern "^import logging|Decision" | Select-Object -First 5
```

Если `import logging` отсутствует — добавить его первой строкой импортов. Если `Decision` не импортирован — дописать его в существующую строку `from app.models.models import ...`.

- [ ] **Шаг 5: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_autoapprove.py
```

Ожидается: `ИТОГО: OK: 31, FAIL: 0` (9 из Task 1 + 22 из этого блока).

- [ ] **Шаг 6: старые тесты должны остаться зелёными**

```powershell
foreach ($t in 'test_v40','test_module5','test_visibility','test_ticketing','test_module3','test_finalize') {
  Write-Host "== $t"; & '.\.venv\Scripts\python.exe' "$t.py" | Select-Object -Last 2
}
```

Ожидается: у всех `FAIL: 0`. Если красное — разбираться, а не подгонять тест: значит обычный путь сдвинулся, чего быть не должно.

- [ ] **Шаг 7: коммит**

```bash
git add backend/app/api/requests.py backend/test_autoapprove.py
git commit -m "feat(согласование): создатель-согласующий не согласовывает сам себя"
```

---

### Task 3: Проверка живьём, документация, полный прогон

**Files:**
- Modify: `CLAUDE.md` (точечная правка, не пересоздавать)
- Modify: `docs/КОНТЕКСТ — передача агенту.md`
- Modify: `docs/Карта функционала (рабочий список).md`
- Modify: `docs/Путь сотрудника (что реально, что заглушка).md`

- [ ] **Шаг 1: проверить живьём на свободном порту**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONIOENCODING='utf-8'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8123
```

В другом окне: войти руководителем (`dept.head@medfarmu.ru` / `test123456`), создать заявку
за «Антипов Степан Александрович» и убедиться в карточке, что этап — «Согласование
генеральным директором», а в «Ходе согласования» этап руководителя отмечен согласованным
с пояснением. Затем войти директором и создать заявку за того же сотрудника — заявка
должна сразу показать «На подписании в СБИС». После проверки — остановить сервер на 8123
и **удалить обе заявки** (иначе они останутся в базе как мусор).

- [ ] **Шаг 2: полный прогон всех тестов**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
$bad=0
foreach ($t in 'test_ad_login','test_autoapprove','test_backup','test_booking_fact','test_corteos','test_finalize','test_handoff','test_limits_edit','test_module3','test_module5','test_module15','test_ticketing','test_v40','test_validation','test_visibility') {
  & '.\.venv\Scripts\python.exe' "$t.py" > $null 2>&1
  if ($LASTEXITCODE -ne 0) { $bad++; Write-Host "КРАСНЫЙ: $t" }
}
Write-Host "Красных тестов: $bad из 15"
```

Ожидается: `Красных тестов: 0 из 15`.

- [ ] **Шаг 3: обновить CLAUDE.md**

Добавить перед блоком «### ✅ Лимиты стали редактируемыми (2026-08-03)»:

```markdown
### ✅ Создатель-согласующий не согласовывает сам себя (2026-08-03)
Заявку создал **руководитель отдела** за своего подчинённого → его этап пропускается,
заявка идёт сразу генеральному директору. Создал **генеральный директор** (за кого угодно,
включая себя) → пропускаются оба согласования, заявка сразу оформляется: «Титул», письма,
документ в 1С, статус «На подписании в СБИС».
Правило — `workflow.stages_to_skip(user, dept_head_name)`, одно место на весь портал.
Пропуск делается **вызовом машины состояний** (`perform_action` с действием «Согласовать»
от имени создателя), а не отдельной веткой: письма, решения и оформление те же самые,
второго пути провести заявку мимо правил не появилось.
- Этап руководителя пропускается, только если создатель — **тот самый** человек, которого
  портал определил согласующим (сравнение ФИО через `normalize_name`). Проверять одну роль
  нельзя: в отделе бывает несколько руководителей, и любой обходил бы согласование.
- Пропущенный этап отмечается **решением «Согласовано» от создателя** с пояснением —
  иначе в «Ходе согласования» была бы дыра без ответственного.
- Превышение лимитов по-прежнему требует комментария при создании, **включая директора**:
  после него причину смотреть уже некому.
- Сбой автосогласования **не отменяет создание** заявки: она остаётся на своём этапе,
  ошибка идёт в журнал, человек согласовывает руками.
Тест: `backend/test_autoapprove.py`.
```

- [ ] **Шаг 4: обновить контекст передачи**

В `docs/КОНТЕКСТ — передача агенту.md`:
- в разделе «Как запускать» изменить «Всего **четырнадцать**» на «Всего **пятнадцать**»,
  дописать `test_autoapprove` в список и обновить число проверок;
- в разделе «Состояние: что работает по-настоящему» дописать предложение:
  «Заявка, созданная руководителем за своего подчинённого, минует его этап; созданная
  генеральным директором — оба согласования и сразу оформляется.»

- [ ] **Шаг 5: обновить карту функционала и путь сотрудника**

В `docs/Карта функционала (рабочий список).md` — в разделе «### 5. Согласование
(руководитель отдела, директор)» дописать строку:

```markdown
- Сделано (2026-08-03): создатель-согласующий не согласовывает сам себя — руководитель,
  создавший заявку за своего подчинённого, минует свой этап; генеральный директор минует
  оба и заявка сразу оформляется. Правило `workflow.stages_to_skip`. Тест `test_autoapprove.py`.
```

В `docs/Путь сотрудника (что реально, что заглушка).md` — в пункте 3 (строки 40–42, про
автоматическое определение руководителя) дописать после существующего текста:

```markdown
   Этап руководителя пропускается и тогда, когда заявку создал сам этот руководитель;
   если заявку создал генеральный директор — пропускаются оба согласования, и заявка
   сразу оформляется (2026-08-03).
```

- [ ] **Шаг 6: коммит**

```bash
git add CLAUDE.md "docs/КОНТЕКСТ — передача агенту.md" "docs/Карта функционала (рабочий список).md" "docs/Путь сотрудника (что реально, что заглушка).md"
git commit -m "docs: пропуск согласования создателем описан в правилах, контексте и карте"
```

- [ ] **Шаг 7: сказать владельцу, что от него нужно**

Простыми словами: перезапустить портал (правки в коде вступают в силу только после
перезапуска) и проверить на одной настоящей заявке. Отправка ветки на GitHub — за ним.
