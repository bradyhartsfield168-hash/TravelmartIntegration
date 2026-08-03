# -*- coding: utf-8 -*-
"""Проверка связи с кабинетом Яндекс Такси. НИЧЕГО не меняет и не заказывает.

Запуск из папки backend:  .venv\\Scripts\\python.exe check_taxi.py
"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from app.core.config import settings
from app.integrations import taxi_yandex
from app.models.db import SessionLocal
from app.models.models import User

if not settings.TAXI_TOKEN:
    print("Ключ не задан (TAXI_TOKEN в backend/.env) — проверять нечего.")
    sys.exit(1)

settings.TAXI_ENABLED = True     # для проверки включаем локально, в .env не трогаем
try:
    users = taxi_yandex.list_users()
except taxi_yandex.TaxiError as exc:
    print("Кабинет не ответил:", exc)
    sys.exit(1)

print(f"Кабинет отвечает. Сотрудников в нём: {len(users)}")
by_email = {(u.get("email") or "").lower(): u for u in users if u.get("email")}
db = SessionLocal()
ours = db.query(User).all()
found = [u for u in ours if u.email.lower() in by_email]
print(f"Наших учётных записей: {len(ours)}, из них есть в кабинете: {len(found)}")
for u in found[:10]:
    print("   ", u.full_name, "|", u.email)
missing = [u for u in ours if u.email.lower() not in by_email]
if missing:
    print(f"Нет в кабинете: {len(missing)} — их портал заведёт сам при первой командировке.")
