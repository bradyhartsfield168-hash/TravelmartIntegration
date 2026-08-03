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
check("поиск по телефону возвращает «ничего»",
      taxi_yandex.find_user_by_phone("+79110343481", "МФД") is None)
check("список поездок пуст", taxi_yandex.list_rides(None, None, "МФД") == [])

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

print("\n--- 6. Подключение доступа ---")
from datetime import date, timedelta
from unittest.mock import patch
from app.models.models import Request, Stage, User, Role
from app.schemas.schemas import RequestCreateIn
from app.api.requests import create_request
from app.services.taxi_access import connect_taxi
from fastapi import HTTPException

hr = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
d1 = date.today() + timedelta(days=5); d2 = d1 + timedelta(days=3)
created = []

def _make(taxi=True, phone="8 (911) 034-34-81", who="Антипов Степан Александрович",
          payer="МФД", keep=True):
    fields = dict(employee_name=who, employee_phone=phone, payer=payer,
                  destination_city="Казань", date_start=d1, date_end=d2,
                  purpose="Решение рабочих вопросов", trip_composition="билеты и отель",
                  transport_type="ж/д", transport_class="купе",
                  transport_cost=6000, accommodation_cost=5000, taxi_wanted=taxi)
    out = create_request(RequestCreateIn(**fields), db, hr)
    if keep:
        created.append(out["id"])
    return db.get(Request, out["id"])

settings.TAXI_ENABLED = True
settings.TAXI_TOKEN_MFD = "ключ-мфд"
settings.TAXI_TOKEN_MFO = "ключ-мфо"
calls = {}
def _fake_limit(title, classes, start, end, org):
    calls["classes"], calls["start"], calls["end"], calls["org"] = classes, start, end, org
    return "lim-1"
def _fake_create_user(fullname, phone, email, limit_id, org):
    calls["phone"], calls["limit"], calls["user_org"] = phone, limit_id, org
    return "u-100"

with patch("app.services.taxi_access.taxi.create_limit", _fake_limit), \
     patch("app.services.taxi_access.taxi.find_user_by_phone", lambda p, o: None), \
     patch("app.services.taxi_access.taxi.create_user", _fake_create_user):
    r = _make()
    connect_taxi(db, r, hr); db.commit()

check("доступ подключён", r.taxi_status == "подключено", f"{r.taxi_status} / {r.taxi_error}")
check("сотрудник записан", r.taxi_user_id == "u-100", r.taxi_user_id)
check("телефон приведён к единому виду", calls.get("phone") == "+79110343481", calls.get("phone"))
check("классы взяты по категории сотрудника", calls.get("classes") == ["econom"], str(calls.get("classes")))
check("лимит выдан с запасом в сутки с каждой стороны",
      calls.get("start") == d1 - timedelta(days=1) and calls.get("end") == d2 + timedelta(days=1),
      f"{calls.get('start')} — {calls.get('end')}")

calls.clear()
with patch("app.services.taxi_access.taxi.create_limit", _fake_limit):
    connect_taxi(db, r, hr); db.commit()
check("повторное подключение не создаёт второй лимит", "classes" not in calls, str(calls))

r2 = _make(taxi=False)
connect_taxi(db, r2, hr); db.commit()
check("не просил такси — ничего не делаем", r2.taxi_status == "не требуется", r2.taxi_status)

r3 = _make(phone=None)
connect_taxi(db, r3, hr); db.commit()
check("нет телефона → понятная ошибка",
      r3.taxi_status == "ошибка" and "телефон" in (r3.taxi_error or "").lower(),
      f"{r3.taxi_status} / {r3.taxi_error}")

from app.integrations.taxi_yandex import TaxiError, TaxiConflict
r4 = _make()
def _boom(*a, **k): raise TaxiError("кабинет недоступен")
with patch("app.services.taxi_access.taxi.create_limit", _boom):
    connect_taxi(db, r4, hr); db.commit()
check("сбой Яндекса → ошибка в заявке, а не исключение наружу",
      r4.taxi_status == "ошибка" and "кабинет недоступен" in (r4.taxi_error or ""),
      f"{r4.taxi_status} / {r4.taxi_error}")

# Занятый телефон обрабатывается ВНУТРИ create_user, поэтому подменяем не его, а самый
# низ — сетевой вызов: иначе тест патчил бы ровно тот код, который проверяет.
r5 = _make()
def _fake_call(method, path, org, *, body=None, params="", idempotency=False):
    if path == "/limit":
        return {"id": "lim-9"}
    if path == "/users/by_phone":
        raise TaxiError("такого сотрудника в кабинете нет")
    if path == "/users":
        raise TaxiConflict({"message": "занято", "extra": {"conflict_user_id": "u-555"}})
    raise AssertionError(f"неожиданный вызов {method} {path}")

with patch("app.integrations.taxi_yandex._call", _fake_call):
    connect_taxi(db, r5, hr); db.commit()
check("телефон занят → берём существующего сотрудника",
      r5.taxi_user_id == "u-555" and r5.taxi_status == "подключено",
      f"{r5.taxi_user_id} / {r5.taxi_status} / {r5.taxi_error}")

print("\n--- 6б. Кто может подключить вручную ---")
from app.api.requests import connect_taxi_endpoint
from app.schemas.schemas import TaxiConnectIn

traveler = User(full_name="Антипов Степан Александрович", email="tmp.antipov@medfarmu.ru",
                role=Role.EMPLOYEE, password_hash="x")
db.add(traveler); db.commit()
r6 = _make(taxi=False)

def _fails(fn, code):
    try:
        fn(); return False
    except HTTPException as exc:
        return exc.status_code == code

check("посторонний сотрудник не подключает чужое такси",
      _fails(lambda: connect_taxi_endpoint(r6.id, TaxiConnectIn(phone="+79110343481"),
                                           db, hr), 403))
with patch("app.services.taxi_access.taxi.create_limit", _fake_limit), \
     patch("app.services.taxi_access.taxi.find_user_by_phone", lambda p, o: None), \
     patch("app.services.taxi_access.taxi.create_user", _fake_create_user):
    connect_taxi_endpoint(r6.id, TaxiConnectIn(phone="+79110343481"), db, traveler)
db.refresh(r6)
check("командируемый подключает сам, отказ при создании не мешает",
      r6.taxi_wanted is True and r6.taxi_status == "подключено",
      f"{r6.taxi_wanted} / {r6.taxi_status}")

r7 = _make(taxi=False)
r7.date_end = date.today() - timedelta(days=1); db.commit()
check("после окончания командировки подключать нечего",
      _fails(lambda: connect_taxi_endpoint(r7.id, None, db, traveler), 422))
traveler2 = traveler      # он же понадобится в блоке 6в — удаляем учётку в самом конце
db.commit()

print("\n--- 6в. Юр. лицо и доступность такси ---")

# Кабинет запоминается в заявке — иначе поездки не разложить по кабинетам
calls.clear()
with patch("app.services.taxi_access.taxi.create_limit", _fake_limit), \
     patch("app.services.taxi_access.taxi.find_user_by_phone", lambda p, o: None), \
     patch("app.services.taxi_access.taxi.create_user", _fake_create_user):
    r8 = _make()
    connect_taxi(db, r8, hr); db.commit()
check("ключ взят по юр. лицу заявки", calls.get("org") == "МФД", str(calls.get("org")))
check("кабинет запомнен в заявке", r8.taxi_org == "МФД", str(r8.taxi_org))

# GreenEmpire: такси недоступно
r9 = _make(payer="GreenEmpire", taxi=False)
r9.taxi_wanted = True; db.commit()          # как будто юр. лицо поменяли после согласования
connect_taxi(db, r9, hr); db.commit()
check("GreenEmpire → такси не подключается",
      r9.taxi_status == "ошибка" and "GreenEmpire" in (r9.taxi_error or ""),
      f"{r9.taxi_status} / {r9.taxi_error}")
check("GreenEmpire → кабинет не запомнен", r9.taxi_org is None, str(r9.taxi_org))

# Пустое юр. лицо
r10 = _make(payer=None, taxi=False)
r10.taxi_wanted = True; db.commit()
connect_taxi(db, r10, hr); db.commit()
check("без юр. лица такси не подключается",
      r10.taxi_status == "ошибка" and "юридическое лицо" in (r10.taxi_error or "").lower(),
      f"{r10.taxi_status} / {r10.taxi_error}")

# Создание заявки: GreenEmpire + такси = отказ; GreenEmpire без такси — обычная заявка
check("заявка GreenEmpire с такси не создаётся",
      _fails(lambda: _make(payer="GreenEmpire", taxi=True, keep=False), 422))
r11 = _make(payer="GreenEmpire", taxi=False)
check("заявка GreenEmpire без такси создаётся", r11.id is not None)

# Кнопка «Подключить» по заявке GreenEmpire — отказ
check("кнопка «Подключить» по GreenEmpire отказывает",
      _fails(lambda: connect_taxi_endpoint(r11.id, TaxiConnectIn(phone="+79110343481"),
                                           db, traveler2), 422))

# Старое значение «ИП Бордей» по-прежнему принимается
r12 = _make(payer="ИП Бордей", taxi=False)
check("старое «ИП Бордей» в заявке принимается", r12.payer == "ИП Бордей", str(r12.payer))

# Незаполненный ключ — это НЕ «такси недоступно»: заявку создать можно, а при подключении
# человек видит, что дело в ненастроенном кабинете, и знает, что надо ждать.
settings.TAXI_TOKEN_MFO = ""
r13 = _make(payer="МФО", taxi=True)
check("заявка МФО создаётся, даже если ключ ещё не задан", r13.id is not None)
connect_taxi(db, r13, hr); db.commit()
check("незаданный ключ объясняется отдельно от «нет кабинета»",
      r13.taxi_status == "ошибка" and "ещё не подключён" in (r13.taxi_error or ""),
      f"{r13.taxi_status} / {r13.taxi_error}")
settings.TAXI_TOKEN_MFO = "ключ-мфо"
db.query(User).filter(User.email == "tmp.antipov@medfarmu.ru").delete(synchronize_session=False)
db.commit()

print("\n--- 7. Поездки раскладываются по заявкам ---")
from datetime import datetime
from app.services.taxi_rides import spread_rides

target = db.get(Request, created[0])
target.taxi_user_id = "u-100"
target.taxi_org = "МФД"
target.date_start = datetime.fromisoformat("2026-09-10T07:30:00+03:00").date()
target.date_end = datetime.fromisoformat("2026-09-12T19:10:00+03:00").date()
target.taxi_orders = None
db.commit()

touched = spread_rides(db, rides, "МФД"); db.commit(); db.refresh(target)
check("заявка получила свои поездки", len(target.taxi_orders or []) == 2,
      str(len(target.taxi_orders or [])))
check("чужая поездка (другой сотрудник) не попала",
      all(o["order_id"] != "99887766554433221100aabbccddeeff" for o in (target.taxi_orders or [])))
check("у завершённой поездки видна стоимость",
      any(o["cost"] == 540.0 for o in (target.taxi_orders or [])), str(target.taxi_orders))
check("незавершённая поездка сохранена без стоимости",
      any(o["cost"] is None for o in (target.taxi_orders or [])))
check("затронута одна заявка", touched == 1, str(touched))

before = json.dumps(target.taxi_orders, ensure_ascii=False, sort_keys=True)
spread_rides(db, rides, "МФД"); db.commit(); db.refresh(target)
check("повтор не задваивает поездки",
      json.dumps(target.taxi_orders, ensure_ascii=False, sort_keys=True) == before)

# Поездка из ДРУГОГО кабинета не должна приклеиться: идентификатор сотрудника у Яндекса
# свой в каждом кабинете, и «u-100» в МФО — это не тот же человек, что «u-100» в МФД.
target.taxi_orders = None; db.commit()
touched_other = spread_rides(db, rides, "МФО"); db.commit(); db.refresh(target)
check("поездка из чужого кабинета не приклеилась к заявке",
      not target.taxi_orders and touched_other == 0,
      f"{touched_other} / {target.taxi_orders}")
spread_rides(db, rides, "МФД"); db.commit()

# Кабинет без заполненного ключа опрос пропускает молча, второй при этом опрашивается.
from app.services.taxi_rides import poll_and_store
asked = []
def _spy_rides(since, till, org):
    asked.append(org)
    return []
settings.TAXI_TOKEN_MFO = ""          # ключ второго кабинета не задан
with patch("app.services.taxi_rides.taxi.list_rides", _spy_rides):
    poll_and_store(db)
check("опрошен только кабинет с ключом", asked == ["МФД"], str(asked))
settings.TAXI_TOKEN_MFO = "ключ-мфо"

settings.TAXI_ENABLED = False

# уборка тестовых заявок
from app.models.models import Decision, AuditLog, Notification, FileRecord
for rid in created:
    for f in db.query(FileRecord).filter(FileRecord.request_id == rid).all():
        Path(f.path).unlink(missing_ok=True); db.delete(f)
    for m in (Decision, AuditLog, Notification):
        db.query(m).filter(m.request_id == rid).delete()
    r = db.get(Request, rid)
    if r is not None: db.delete(r)
db.commit()
print(f"(тестовые заявки удалены: {created})")

print("\n--- 8. Ключ выбирается по юридическому лицу ---")
from app.integrations.taxi_yandex import TAXI_ORGS, token_for

settings.TAXI_TOKEN_MFD = "ключ-мфд"
settings.TAXI_TOKEN_MFO = "ключ-мфо"
settings.TAXI_CLIENT_ID_MFD = "каб-мфд"
settings.TAXI_CLIENT_ID_MFO = ""

check("кабинеты есть только у МФД и МФО", set(TAXI_ORGS) == {"МФД", "МФО"}, str(TAXI_ORGS))
check("у МФД свой ключ", token_for("МФД") == ("ключ-мфд", "каб-мфд"), str(token_for("МФД")))
check("у МФО свой ключ", token_for("МФО") == ("ключ-мфо", ""), str(token_for("МФО")))
check("у GreenEmpire кабинета нет", token_for("GreenEmpire") is None)
check("пустое юр. лицо — кабинета нет", token_for(None) is None and token_for("") is None)
check("незнакомое юр. лицо — кабинета нет", token_for("ООО Ромашка") is None)

settings.TAXI_TOKEN_MFO = ""
check("кабинет без заполненного ключа считается неподключённым", token_for("МФО") is None)
settings.TAXI_TOKEN_MFO = "ключ-мфо"

print(f"\nИТОГО: OK: {ok}, FAIL: {fail}")
sys.exit(1 if fail else 0)
