# -*- coding: utf-8 -*-
"""Проверка связи с кабинетами Яндекс Такси. НИЧЕГО не меняет и не заказывает.

Запуск из папки backend:  .venv\\Scripts\\python.exe check_taxi.py
"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from app.core.config import settings
from app.integrations import taxi_yandex
from app.models.db import SessionLocal
from app.models.models import User

settings.TAXI_ENABLED = True     # для проверки включаем локально, в .env не трогаем

db = SessionLocal()
ours = db.query(User).all()
checked = 0
for org in taxi_yandex.TAXI_ORGS:
    if taxi_yandex.token_for(org) is None:
        print(f"[{org}] ключ не задан — кабинет пропущен.")
        continue
    checked += 1
    try:
        users = taxi_yandex.list_users(org)
    except taxi_yandex.TaxiError as exc:
        print(f"[{org}] кабинет не ответил: {exc}")
        continue
    by_email = {(u.get("email") or "").lower(): u for u in users if u.get("email")}
    found = [u for u in ours if u.email.lower() in by_email]
    print(f"[{org}] отвечает. Сотрудников в кабинете: {len(users)}; "
          f"наших учётных записей там: {len(found)} из {len(ours)}")
    for u in found[:10]:
        print("     ", u.full_name, "|", u.email)

if not checked:
    print("Ни один ключ не задан (TAXI_TOKEN_MFD / TAXI_TOKEN_MFO в backend/.env).")
    sys.exit(1)
