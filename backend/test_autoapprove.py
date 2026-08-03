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
