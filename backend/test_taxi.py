# -*- coding: utf-8 -*-
"""Тесты корпоративного такси: разбор ответов Яндекса, подключение доступа, поездки.
Живого ключа нет — работаем на записанных образцах. Запуск: python test_taxi.py"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401
from app.core.config import settings
settings.ONEC_ENABLED = False

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

print("\n--- 1. Телефон приводится к единому виду ---")
from app.integrations.taxi_yandex import normalize_phone, TAXI_CLASSES

for raw in ("8 (911) 034-34-81", "+7 911 034 34 81", "79110343481", "8-911-034-34-81"):
    got = normalize_phone(raw)
    check(f"«{raw}» → +79110343481", got == "+79110343481", got)
check("пустой телефон → ничего", normalize_phone("") is None)
check("мусор вместо телефона → ничего", normalize_phone("нет телефона") is None)
check("короткий номер не принимается", normalize_phone("+7911") is None)

print("\n--- 2. Известные классы машин ---")
check("эконом и комфорт известны", "econom" in TAXI_CLASSES and "comfort" in TAXI_CLASSES)
check("у каждого класса есть русское название",
      all(isinstance(v, str) and v for v in TAXI_CLASSES.values()))

print("\n--- 3. Разбор поездок из ответа партнёра ---")
import json
from pathlib import Path
from app.integrations.taxi_yandex import parse_rides

sample = json.loads(Path("tests_data/taxi/orders_list.json").read_text(encoding="utf-8"))
rides = parse_rides(sample)
check("разобрано три поездки", len(rides) == 3, str(len(rides)))
done = [r for r in rides if r.cost is not None]
check("у завершённой поездки есть стоимость", done and done[0].cost == 540.0,
      str(done and done[0].cost))
active = [r for r in rides if r.cost is None]
check("незавершённая поездка приходит без стоимости и не ломает разбор", len(active) == 1)
check("адреса разобраны",
      rides[0].source and rides[0].destination, f"{rides[0].source} → {rides[0].destination}")
check("сотрудник у поездки известен", all(r.user_id for r in rides))

print("\n--- 4. При выключенном такси в сеть не ходим ---")
from app.integrations import taxi_yandex
settings.TAXI_ENABLED = False
check("поиск по телефону возвращает «ничего»", taxi_yandex.find_user_by_phone("+79110343481") is None)
check("список поездок пуст", taxi_yandex.list_rides(None, None) == [])

print("\n--- 5. Класс машины по категории сотрудника ---")
from app.models.db import SessionLocal
from app.models.models import Employee, LimitRule
from app.services.limits import taxi_classes_for

db = SessionLocal()
check("у рядового сотрудника — эконом",
      taxi_classes_for(db, Employee.CAT_STAFF) == ["econom"],
      str(taxi_classes_for(db, Employee.CAT_STAFF)))
check("у руководства — несколько классов",
      len(taxi_classes_for(db, Employee.CAT_MANAGEMENT)) >= 2,
      str(taxi_classes_for(db, Employee.CAT_MANAGEMENT)))
check("у генерального директора ограничения нет",
      taxi_classes_for(db, Employee.CAT_GENDIR) == [],
      str(taxi_classes_for(db, Employee.CAT_GENDIR)))

# Пропавшая строка норм не должна открывать бизнес-класс
staff = db.get(LimitRule, Employee.CAT_STAFF)
db.delete(staff); db.commit()
check("нет строки норм → самый строгий класс, а не «без ограничения»",
      taxi_classes_for(db, Employee.CAT_STAFF) == ["econom"],
      str(taxi_classes_for(db, Employee.CAT_STAFF)))
from app.services.seed import seed_limits
seed_limits(db)

print(f"\nИТОГО: OK: {ok}, FAIL: {fail}")
sys.exit(1 if fail else 0)
