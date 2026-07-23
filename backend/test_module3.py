# -*- coding: utf-8 -*-
"""Тесты модуля 3 (создание заявки: кто за кого + авто-почта). Запуск: python test_module3.py"""
import io, sys
from datetime import date, timedelta
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401
from app.models.db import SessionLocal
from app.services.employees import resolve_traveler_email

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()

print("=== resolve_traveler_email (AD выключен → запас по учётке) ===")
check("почта по ФИО из учётки (директор)",
      resolve_traveler_email(db, "Бордей Николай") == "nikolay.bordey@medfarmu.ru",
      resolve_traveler_email(db, "Бордей Николай"))
check("неизвестный ФИО → None", resolve_traveler_email(db, "Ктототут Неизвестный Иванович") is None)

db.close()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
