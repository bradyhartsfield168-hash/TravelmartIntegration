# -*- coding: utf-8 -*-
"""Само-проверка валидации схемы заявки (БЕЗ базы).

Проверяем допустимые значения payer и trip_composition в RequestCreateIn.

Запуск (из папки backend):  python test_validation.py
"""
import io
import sys
from datetime import date, timedelta

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from pydantic import ValidationError
from app.schemas.schemas import RequestCreateIn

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


d1 = date.today() + timedelta(days=10)
d2 = d1 + timedelta(days=2)
base = dict(employee_name="Иванов Иван Иванович", destination_city="Санкт-Петербург",
            date_start=d1, date_end=d2, purpose="Решение рабочих вопросов")

# 1. Валидные значения — заявка создаётся
try:
    RequestCreateIn(**base, payer="МФД", trip_composition="билеты и отель")
    check("валидные payer + trip_composition", True)
except ValidationError as e:
    check("валидные payer + trip_composition", False, str(e))

# 2. Недопустимый payer — ошибка
try:
    RequestCreateIn(**base, payer="Неведомо")
    check("недопустимый payer отклонён", False, "исключения не было")
except ValidationError:
    check("недопустимый payer отклонён", True)

# 3. Недопустимый trip_composition — ошибка
try:
    RequestCreateIn(**base, trip_composition="что-то")
    check("недопустимый trip_composition отклонён", False, "исключения не было")
except ValidationError:
    check("недопустимый trip_composition отклонён", True)

# 4. None допускается (поля необязательные)
try:
    RequestCreateIn(**base)
    check("None в payer/trip_composition допускается", True)
except ValidationError as e:
    check("None в payer/trip_composition допускается", False, str(e))

print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
