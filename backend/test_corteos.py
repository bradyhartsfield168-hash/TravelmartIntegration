# -*- coding: utf-8 -*-
"""Тесты интеграции с Демлинк (Corteos): разбор ответа, сопоставление, ссылка перехода.
Живых вызовов к партнёру НЕТ — всё на записанных образцах.
Запуск: python test_corteos.py"""
import io, sys
import threading
import time
import urllib.error
from datetime import date, datetime, timedelta
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa  — поднимает настройки и базу, как в остальных тестах
from app.integrations.corteos import parse_reservation

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

SAMPLE = (Path(__file__).parent / "tests_data" / "corteos" / "reservation_v3.xml").read_text(encoding="utf-8")

print("\n=== 1. Разбор ответа заказа ===")
r = parse_reservation(SAMPLE)
check("наш номер заявки вернулся", r.outer_id == "42", f"получено {r.outer_id!r}")
check("их номер командировки сохранён", r.trip_number == "7781234", f"получено {r.trip_number!r}")
check("дата выезда", r.fact.date_departure == date(2026, 8, 10), f"получено {r.fact.date_departure}")
check("дата возвращения", r.fact.date_arrival == date(2026, 8, 12), f"получено {r.fact.date_arrival}")
check("город назначения", r.fact.destination_city == "Санкт-Петербург", f"получено {r.fact.destination_city!r}")
check("вид транспорта", r.fact.transport_type == "ж/д", f"получено {r.fact.transport_type!r}")
check("класс", r.fact.transport_class == "купе", f"получено {r.fact.transport_class!r}")
check("стоимость билетов", r.fact.transport_cost == 11800, f"получено {r.fact.transport_cost}")
check("проживание за сутки", r.fact.accommodation_cost == 7200, f"получено {r.fact.accommodation_cost}")
check("билеты вытащены", len(r.pdfs) == 2, f"получено {len(r.pdfs)}")
_names = " ".join(name for name, _ in r.pdfs)
check("скан паспорта в папку заявки не попал", "Паспорт" not in _names, _names)
check("ваучер отеля не считается билетом", "Ваучер" not in _names, _names)
check("билет, отданный дважды (у поездки и у заказа), не задвоился",
      len({name for name, _ in r.pdfs}) == 2, _names)
check("имя файла осмысленное", r.pdfs and r.pdfs[0][0].endswith(".pdf"), f"получено {r.pdfs[:1]}")
check("содержимое раскодировано", r.pdfs and r.pdfs[0][1].startswith(b"%PDF"), "не PDF")

print("\n=== 2. Краевые случаи (по итогам ревью) ===")

# Дефект 1: у транспортного заказа нет <Price> — цена должна остаться None, а не
# стать 0.0 (иначе apply_booking_fact примет 0.0 за настоящую цену и затрёт плановую
# сумму, которую ввёл сотрудник).
XML_NO_PRICE = """<Root><Result>
  <OuterId>MFO-1</OuterId>
  <Reserves>
    <ReservationModelV3>
      <id_Reserve>1</id_Reserve>
      <id_ReserveType>2</id_ReserveType>
      <DateStart>2026-01-01T08:00:00</DateStart>
      <DateEnd>2026-01-02T08:00:00</DateEnd>
      <Currency>RUB</Currency>
      <Transport><SelectedTransport>
        <TransportSegmentV3>
          <OriginName>Москва</OriginName>
          <DestinationName>Казань</DestinationName>
          <DepartureDate>2026-01-01</DepartureDate>
          <ArrivalDate>2026-01-01</ArrivalDate>
          <TransportCategoryName>Плацкарт</TransportCategoryName>
        </TransportSegmentV3>
      </SelectedTransport></Transport>
    </ReservationModelV3>
  </Reserves>
</Result></Root>"""
r1 = parse_reservation(XML_NO_PRICE)
check("нет <Price> у транспорта — цена None, не 0.0", r1.fact.transport_cost is None,
      f"получено {r1.fact.transport_cost!r}")

# Дефект 2: мусор в id_ReserveType не должен ронять весь разбор исключением.
XML_BAD_TYPE = """<Root><Result>
  <OuterId>MFO-2</OuterId>
  <Reserves>
    <ReservationModelV3>
      <id_Reserve>1</id_Reserve>
      <id_ReserveType>не число</id_ReserveType>
      <DateStart>2026-01-01T08:00:00</DateStart>
      <DateEnd>2026-01-02T08:00:00</DateEnd>
      <Price>1000</Price>
    </ReservationModelV3>
  </Reserves>
</Result></Root>"""
try:
    parse_reservation(XML_BAD_TYPE)
    check("мусор в id_ReserveType не роняет разбор", True)
except ValueError as exc:
    check("мусор в id_ReserveType не роняет разбор", False, f"упало: {exc}")

# Дефект 3: заказ «только отель» (без билетов) — свои даты берутся из отеля.
XML_HOTEL_ONLY = """<Root><Result>
  <OuterId>MFO-3</OuterId>
  <Reserves>
    <ReservationModelV3>
      <id_Reserve>1</id_Reserve>
      <id_ReserveType>3</id_ReserveType>
      <DateStart>2026-02-01T14:00:00</DateStart>
      <DateEnd>2026-02-03T12:00:00</DateEnd>
      <Price>10000</Price>
      <Hotel><SelectedHotel>
        <HotelCity>Казань</HotelCity>
      </SelectedHotel></Hotel>
    </ReservationModelV3>
  </Reserves>
</Result></Root>"""
r3 = parse_reservation(XML_HOTEL_ONLY)
check("отель без транспорта — дата выезда из отеля", r3.fact.date_departure == date(2026, 2, 1),
      f"получено {r3.fact.date_departure}")
check("отель без транспорта — дата возвращения из отеля", r3.fact.date_arrival == date(2026, 2, 3),
      f"получено {r3.fact.date_arrival}")

# Дефект 4: второй отель без своих дат не должен наследовать «сутки» первого отеля.
XML_TWO_HOTELS = """<Root><Result>
  <OuterId>MFO-4</OuterId>
  <Reserves>
    <ReservationModelV3>
      <id_Reserve>1</id_Reserve>
      <id_ReserveType>3</id_ReserveType>
      <DateStart>2026-02-01T14:00:00</DateStart>
      <DateEnd>2026-02-03T12:00:00</DateEnd>
      <Price>10000</Price>
    </ReservationModelV3>
    <ReservationModelV3>
      <id_Reserve>2</id_Reserve>
      <id_ReserveType>3</id_ReserveType>
      <Price>3000</Price>
    </ReservationModelV3>
  </Reserves>
</Result></Root>"""
r4 = parse_reservation(XML_TWO_HOTELS)
check("второй отель без дат — сутки не унаследованы от первого", r4.fact.accommodation_cost == 3000,
      f"получено {r4.fact.accommodation_cost}")

# Дефект 5: два вложения с одинаковой подписью — имена файлов не должны совпадать
# (иначе при сохранении на диск один билет затрёт другой).
XML_DUP_FILES = """<Root><Result>
  <OuterId>MFO-5</OuterId>
  <Files>
    <FileContainer>
      <Caption>Билет</Caption>
      <FileExtension>pdf</FileExtension>
      <FileBase64>JVBERi0xLjQK</FileBase64>
    </FileContainer>
    <FileContainer>
      <Caption>Билет</Caption>
      <FileExtension>pdf</FileExtension>
      <FileBase64>JVBERi0xLjQK</FileBase64>
    </FileContainer>
  </Files>
</Result></Root>"""
# Дефект 6: номера билета (TickNum) нет ни у одного вложения — тогда паспорт отсекает
# ТОЛЬКО признак «документ путешественника». Без этого случая проверка «паспорт не попал
# в папку заявки» проходила бы и на коде без такого фильтра.
XML_NO_TICKNUM = """<Root><Result>
  <OuterId>6</OuterId>
  <Files>
    <FileContainer>
      <Caption>Билет Москва - Казань</Caption>
      <FileExtension>pdf</FileExtension>
      <FileBase64>JVBERi0xLjQK</FileBase64>
      <IsTravellerDocument>false</IsTravellerDocument>
      <id_File>7001</id_File>
    </FileContainer>
    <FileContainer>
      <Caption>Паспорт РФ Иванов</Caption>
      <FileExtension>pdf</FileExtension>
      <FileBase64>JVBERi0xLjQK</FileBase64>
      <IsTravellerDocument>true</IsTravellerDocument>
      <id_File>7002</id_File>
    </FileContainer>
  </Files>
</Result></Root>"""
names6 = [name for name, _ in parse_reservation(XML_NO_TICKNUM).pdfs]
check("паспорт отсеян признаком документа путешественника (номера билета нет ни у кого)",
      names6 == ["Билет Москва - Казань.pdf"], f"получено {names6}")

r5 = parse_reservation(XML_DUP_FILES)
names5 = [name for name, _ in r5.pdfs]
check("одинаковые подписи — разные имена файлов", len(set(names5)) == len(names5),
      f"получено {names5}")

print("\n=== 3. Выключатель (CORTEOS_ENABLED=false) ===")
from app.core.config import settings
from app.integrations import corteos
settings.CORTEOS_ENABLED = False
check("при выключенной интеграции заказ не запрашивается", corteos.fetch_reservation(id_complex=1) is None)
check("при выключенной интеграции список изменений пуст", corteos.list_changed_reserves() == [])

print("\n=== 4. Срок жизни токена ===")
# Сеть не трогаем: подменяем corteos._call на функцию, отдающую заготовленный ответ.
settings.CORTEOS_ENABLED = True
settings.CORTEOS_LOGIN = "test@example.ru"
settings.CORTEOS_PASSWORD = "x"
_orig_call = corteos._call

TOKEN_WITH_DATE = """<?xml version="1.0"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body><LoginResponse><LoginResult>
    <TokenValue>ABC123</TokenValue>
    <DateValid>2099-01-01T10:00:00</DateValid>
  </LoginResult></LoginResponse></soap:Body>
</soap:Envelope>"""
corteos._token = None
corteos._call = lambda *a, **k: TOKEN_WITH_DATE
token = corteos.get_token()
expected = datetime(2099, 1, 1, 10, 0, 0) - timedelta(minutes=10)
check("срок токена взят из DateValid ответа партнёра", token == "ABC123"
      and corteos._token is not None and corteos._token[1] == expected,
      f"получено token={token!r} valid_until={corteos._token[1] if corteos._token else None}")

TOKEN_NO_DATE = """<?xml version="1.0"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body><LoginResponse><LoginResult>
    <TokenValue>DEF456</TokenValue>
  </LoginResult></LoginResponse></soap:Body>
</soap:Envelope>"""
corteos._token = None
before = datetime.now()
corteos._call = lambda *a, **k: TOKEN_NO_DATE
token2 = corteos.get_token()
fallback_delta = abs((corteos._token[1] - (before + timedelta(days=1) - timedelta(minutes=10))).total_seconds())
check("нет DateValid в ответе — работает запасной расчёт (около суток)",
      token2 == "DEF456" and fallback_delta < 5,
      f"получено valid_until={corteos._token[1] if corteos._token else None}")
corteos._call = _orig_call
corteos._token = None

print("\n=== 5. Сброс токена при отказе авторизации ===")
# Токен «валиден» по нашим часам, но партнёр отвечает 401 — следующий вызов должен
# получить новый токен, а не биться в ту же стену до перезапуска сервера.
corteos._token = ("STALE", datetime.now() + timedelta(hours=1))
_orig_urlopen = corteos.urllib.request.urlopen
corteos.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(
    urllib.error.HTTPError("http://x", 401, "Unauthorized", None, None))
try:
    corteos.fetch_reservation(id_complex=1)
finally:
    corteos.urllib.request.urlopen = _orig_urlopen
check("после отказа авторизации кэш токена сброшен", corteos._token is None,
      f"получено {corteos._token}")

# По их «Введению» просроченный токен отдаётся кодом 500, а не 401 — раньше портал такой
# ответ за отказ авторизации не считал и оставался с мёртвым токеном до перезапуска.
corteos._token = ("STALE", datetime.now() + timedelta(hours=1))
corteos.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(
    urllib.error.HTTPError("http://x", 500, "Internal Server Error", None, None))
try:
    corteos.fetch_reservation(id_complex=1)
finally:
    corteos.urllib.request.urlopen = _orig_urlopen
check("просроченный токен (ответ 500) тоже сбрасывает кэш", corteos._token is None,
      f"получено {corteos._token}")

print("\n=== 6. Битый (не-XML) ответ партнёра не роняет разбор ===")
# Воспроизводим находку ревью: страница ошибки прокси / обрезанное тело вместо XML.
# Раньше падало исключением не в get_token, а в fetch_reservation/list_changed_reserves,
# потому что они зовут get_token ДО своей собственной защиты разбора ответа.
settings.CORTEOS_ENABLED = True
settings.CORTEOS_LOGIN = "test@example.ru"
settings.CORTEOS_PASSWORD = "x"
corteos._token = None
corteos._call = lambda *a, **k: "это не XML, а страница ошибки прокси"
try:
    token = corteos.get_token()
    check("битый ответ на Login не роняет get_token", token is None, f"получено {token!r}")
except Exception as exc:
    check("битый ответ на Login не роняет get_token", False, f"вылетело исключение: {exc!r}")

corteos._token = None
try:
    result = corteos.fetch_reservation(id_complex=1)
    check("fetch_reservation не падает при битом ответе на Login", result is None, f"получено {result!r}")
except Exception as exc:
    check("fetch_reservation не падает при битом ответе на Login", False, f"вылетело исключение: {exc!r}")

corteos._token = None
try:
    result = corteos.list_changed_reserves()
    check("list_changed_reserves не падает при битом ответе на Login", result == [], f"получено {result!r}")
except Exception as exc:
    check("list_changed_reserves не падает при битом ответе на Login", False, f"вылетело исключение: {exc!r}")

corteos._call = _orig_call
corteos._token = None

print("\n=== 7. Срок токена со смещением часового пояса ===")
# Партнёр вправе прислать DateValid со смещением (+03:00), а не только «голое» время.
TOKEN_TZ = """<?xml version="1.0"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body><LoginResponse><LoginResult>
    <TokenValue>TZ789</TokenValue>
    <DateValid>2099-01-01T10:00:00+03:00</DateValid>
  </LoginResult></LoginResponse></soap:Body>
</soap:Envelope>"""
corteos._call = lambda *a, **k: TOKEN_TZ
try:
    token = corteos.get_token()
    # сравнение "aware > naive" валится TypeError'ом — сюда бы и упало без фикса
    still_valid = corteos._token is not None and corteos._token[1] > datetime.now()
    check("срок со смещением пояса разобран и сравним с datetime.now() без ошибки",
          token == "TZ789" and corteos._token[1].tzinfo is None and still_valid,
          f"получено token={token!r} valid_until={corteos._token[1] if corteos._token else None}")
except TypeError as exc:
    check("срок со смещением пояса разобран и сравним с datetime.now() без ошибки", False,
          f"упало TypeError: {exc}")
corteos._call = _orig_call
corteos._token = None

print("\n=== 8. Отказ авторизации на самом Login не вешает поток ===")
# _call(holding_token_lock=True) сбрасывает кэш БЕЗ повторного захвата _token_lock —
# иначе (лок уже держит get_token) поток бы навсегда завис на self-deadlock.
# Гоняем в отдельном потоке с join(timeout=...), чтобы регрессия не подвесила тест навечно.
corteos._token = None
_orig_urlopen2 = corteos.urllib.request.urlopen
corteos.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(
    urllib.error.HTTPError("http://x", 401, "Unauthorized", None, None))
_result_holder = {}
def _call_get_token():
    _result_holder["token"] = corteos.get_token()
_t = threading.Thread(target=_call_get_token, daemon=True)
_t.start()
_t.join(timeout=5)
corteos.urllib.request.urlopen = _orig_urlopen2
check("401 на сам Login не вешает поток (нет самоблокировки на _token_lock)",
      not _t.is_alive() and _result_holder.get("token") is None,
      f"поток жив={_t.is_alive()}, результат={_result_holder.get('token')!r}")

settings.CORTEOS_ENABLED = False
corteos._token = None

print("\n=== 3. Сопоставление брони с заявкой ===")
from datetime import timedelta
from sqlalchemy import select
from app.models.db import SessionLocal
from app.models.models import User, Request, Stage, Notification
from app.schemas.schemas import RequestCreateIn
from app.api.requests import create_request
from app.services.booking_sync import apply_reservation
from app.integrations.corteos import ParsedReservation
from app.services.booking_fact import BookingFact

db = SessionLocal()
director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
d1 = date.today() + timedelta(days=9); d2 = d1 + timedelta(days=2)
out = create_request(RequestCreateIn(
    employee_name="Виноградов Алексей Евгеньевич", payer="МФД",
    destination_city="Санкт-Петербург", date_start=d1, date_end=d2,
    purpose="Решение рабочих вопросов", trip_composition="билеты и отель",
    transport_type="ж/д", transport_class="купе",
    transport_cost=6000, accommodation_cost=5000), db, director)
req_id = out["id"]

parsed = ParsedReservation(
    outer_id=str(req_id), trip_number="7781234",
    fact=BookingFact(trip_number="7781234", date_departure=d1, date_arrival=d2,
                     destination_city="Санкт-Петербург", transport_type="ж/д",
                     transport_class="купе", transport_cost=6000, accommodation_cost=5000))
res = apply_reservation(db, parsed)
check("заявка найдена по нашему номеру", res["matched"] and res["request_id"] == req_id, str(res))
check("факт сохранён в заявке", (db.get(Request, req_id).booking_fact or {}).get("fact") is not None)

before = db.scalar(select(Notification).order_by(Notification.id.desc()))
lost = ParsedReservation(outer_id="999999", trip_number="7781299", fact=BookingFact())
res2 = apply_reservation(db, lost)
after = db.scalar(select(Notification).order_by(Notification.id.desc()))
check("чужая бронь не сопоставлена", res2["matched"] is False, str(res2))
check("администратору ушло письмо", after is not None and (before is None or after.id != before.id))

res3 = apply_reservation(db, parsed)
check("повтор ничего не ломает", res3["matched"] is True, str(res3))

# Та же несопоставленная бронь во второй раз — письмо администратору НЕ дублируется
# (иначе при каждом опросе один и тот же мусор от партнёра плодил бы спам).
before2 = db.scalar(select(Notification).order_by(Notification.id.desc()))
res4 = apply_reservation(db, lost)
after2 = db.scalar(select(Notification).order_by(Notification.id.desc()))
check("повторная несопоставленная бронь не плодит письма",
      res4["matched"] is False and after2 is not None and before2 is not None
      and after2.id == before2.id)

print("\n=== 3b. Отклонённая бронь не подменяет билеты и номер закрытой заявки ===")
from pathlib import Path
from app.models.models import FileRecord, AuditLog
from app.services.pdf_service import attach_ticket_pdfs

out_closed = create_request(RequestCreateIn(
    employee_name="Дроздова Мария Игоревна", payer="МФД",
    destination_city="Казань", date_start=d1, date_end=d2,
    purpose="Обучение", trip_composition="билеты и отель",
    transport_type="ж/д", transport_class="купе",
    transport_cost=4000, accommodation_cost=3000), db, director)
closed_id = out_closed["id"]
closed_req = db.get(Request, closed_id)
# терминальный этап — командировка уже ушла на подписание, задним числом не меняем
closed_req.stage = Stage.SBIS_SIGNING
# номер НЕ задаём заранее: старый код перезаписывает external_id ДО применения факта,
# если он ещё пуст — именно так и проявляется баг с порядком операций.
attach_ticket_pdfs(db, closed_req, [
    ("Билет туда.pdf", b"%PDF-OLD-DEPARTURE"),
    ("Билет обратно.pdf", b"%PDF-OLD-ARRIVAL"),
])
db.commit()

dep_before = db.scalars(select(FileRecord).where(
    FileRecord.request_id == closed_id, FileRecord.file_type == FileRecord.PDF_DEPARTURE)).first()
arr_before = db.scalars(select(FileRecord).where(
    FileRecord.request_id == closed_id, FileRecord.file_type == FileRecord.PDF_ARRIVAL)).first()
dep_bytes_before = Path(dep_before.path).read_bytes()
arr_bytes_before = Path(arr_before.path).read_bytes()

late = ParsedReservation(
    outer_id=str(closed_id), trip_number="NEWTRIP999",
    fact=BookingFact(trip_number="NEWTRIP999", date_departure=d1, date_arrival=d2,
                     destination_city="Казань", transport_type="ж/д",
                     transport_class="купе", transport_cost=99999, accommodation_cost=99999),
    pdfs=[("Новый билет.pdf", b"%PDF-NEW-SHOULD-NOT-LAND")])
res_closed = apply_reservation(db, late)
check("отклонённая бронь: наружу видно, что данные не приняты",
      res_closed["matched"] is True and res_closed.get("applied") is False
      and bool(res_closed.get("reason")), str(res_closed))

db.refresh(closed_req)
check("номер командировки не перезаписан", closed_req.external_id is None,
      closed_req.external_id)

dep_after = db.scalars(select(FileRecord).where(
    FileRecord.request_id == closed_id, FileRecord.file_type == FileRecord.PDF_DEPARTURE)).first()
arr_after = db.scalars(select(FileRecord).where(
    FileRecord.request_id == closed_id, FileRecord.file_type == FileRecord.PDF_ARRIVAL)).first()
check("билет «отправление» не подменён", dep_after is not None and dep_after.id == dep_before.id
      and Path(dep_after.path).read_bytes() == dep_bytes_before)
check("билет «прибытие» не подменён", arr_after is not None and arr_after.id == arr_before.id
      and Path(arr_after.path).read_bytes() == arr_bytes_before)

honest_entry = db.scalars(select(AuditLog).where(
    AuditLog.request_id == closed_id, AuditLog.action == "Факт брони не применён")).first()
check("в журнале осталась честная запись о том, что бронь приходила", honest_entry is not None)

# уборка: файлы на диске + запись заявки
for rec in (dep_after, arr_after):
    if rec is not None:
        Path(rec.path).unlink(missing_ok=True)
db.query(Request).filter(Request.id == closed_id).delete(); db.commit()

# Прежняя проверка «бронь без обоих номеров шлёт письмо каждый раз» закрепляла неверное
# поведение: разбор без данных заказа и без номеров — это сбой партнёра, а не бронь.
# Правильное поведение проверяется ниже, в разделе 7.

db.query(Request).filter(Request.id == req_id).delete(); db.commit()

print("\n=== 4. Переход к поставщику ===")
from app.integrations.corteos import build_sso_link, build_sso_request

settings.CORTEOS_ENABLED = False
check("выключено — ссылки нет, и ничего не падает", build_sso_link(None) is None)

body = build_sso_request(outer_id="42", origin="Москва", destination="Санкт-Петербург",
                         date_start=d1, date_end=d2, employee_name="Иванов Иван Иванович",
                         employee_email="ivanov@medfarmu.ru")
check("наш номер попал в запрос", "<OuterId>42</OuterId>" in body)
check("маршрут заполнен", "<Destination>Санкт-Петербург</Destination>" in body)
check("сотрудник передан", "Иванов" in body)
check("пространство имён верное", 'xmlns="https://sso.corteos.ru/"' in body)

# По контракту (docs/corteos_wsdl/sso.wsdl) ФИО у Person — атрибуты, а не вложенные
# теги; регрессия на «плоский» вариант с <FirstName> партнёр молча проигнорирует.
check("ФИО передано атрибутами узла Person, а не тегами",
      'FirstName="Иван"' in body and "<FirstName>" not in body, body)

# Класс: авиа → /Avia, всё остальное (в т.ч. ж/д и пусто) → /Rail
class _FakeReq:
    def __init__(self, transport_type):
        self.id = 777
        self.destination_city = "Казань"
        self.date_start, self.date_end = d1, d2
        self.employee_name = "Петров Пётр Петрович"
        self.employee_email = "petrov@medfarmu.ru"
        self.transport_type = transport_type

settings.CORTEOS_ENABLED = True
settings.CORTEOS_GROUP_KEY = ""
check("включено, но нет ключа группы — ссылки нет, наружу не ходим",
      build_sso_link(_FakeReq("ж/д")) is None)

settings.CORTEOS_GROUP_KEY = "secret-key"
settings.CORTEOS_GROUP_ID = 5
settings.CORTEOS_PORTAL_URL = "https://demo.corteos.ru"
SET_RESPONSE = """<?xml version="1.0"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body><SetResponse><SetResult><CorteosId>ABCD-1234</CorteosId></SetResult></SetResponse></soap:Body>
</soap:Envelope>"""
corteos._call = lambda *a, **k: SET_RESPONSE
link_rail = build_sso_link(_FakeReq("ж/д"))
link_avia = build_sso_link(_FakeReq("Авиа"))
check("ссылка ж/д собрана верно (portalId + jumpTo=/Rail)",
      link_rail == "https://demo.corteos.ru/mods/ssoentrance/go/?portalId=ABCD-1234&jumpTo=/Rail",
      link_rail)
check("ссылка авиа ведёт на /Avia (регистр вида транспорта не важен)",
      link_avia is not None and link_avia.endswith("jumpTo=/Avia"), link_avia)

# Партнёр ответил, но без CorteosId (например, чужая ошибка в теле) — не падаем, а None
corteos._call = lambda *a, **k: "<Root><Result>что-то не то</Result></Root>"
check("ответ без CorteosId — ссылки нет, без исключения", build_sso_link(_FakeReq("ж/д")) is None)

# Партнёр вернул не-XML (страница ошибки) — тоже не падаем
corteos._call = lambda *a, **k: "это не XML"
check("битый ответ на переход не роняет build_sso_link", build_sso_link(_FakeReq("ж/д")) is None)

corteos._call = _orig_call
settings.CORTEOS_ENABLED = False
settings.CORTEOS_GROUP_KEY = ""
settings.CORTEOS_GROUP_ID = 0
settings.CORTEOS_PORTAL_URL = ""

print("\n=== 5. Список изменений: id_Reserve — атрибут, а не тег ===")
# Образец ответа GetReservesStateChangeList (см. tests_data/corteos/state_changes.xml).
# Пока номер читался вложенным тегом, список всегда выходил пустым — фоновый опрос
# не находил ничего и молчал об этом.
CHANGES_SAMPLE = (Path(__file__).parent / "tests_data" / "corteos" / "state_changes.xml").read_text(encoding="utf-8")
settings.CORTEOS_ENABLED = True
settings.CORTEOS_LOGIN = "test@example.ru"
corteos._token = ("TOKEN", datetime.now() + timedelta(hours=1))
corteos._call = lambda *a, **k: CHANGES_SAMPLE
try:
    changed = corteos.list_changed_reserves()
    reserves = [num for _, num in changed]
    check("номера изменившихся заказов прочитаны из атрибутов", reserves == [5550001, 5550002],
          f"получено {changed!r}")
    check("у каждого изменения есть свой ключ (для отсева уже обработанных)",
          len({key for key, _ in changed}) == 2, f"получено {changed!r}")
except Exception as exc:
    check("номера изменившихся заказов прочитаны из атрибутов", False, f"упало: {exc!r}")
corteos._call = _orig_call
corteos._token = None

print("\n=== 6. Класс билета партнёра приводится к нашим словам ===")
from app.integrations.corteos import normalize_class
from app.services.limits import check_limits
from app.models.models import Employee

for raw, expect in [("Плацкартный", "плацкарт"), ("Купейный", "купе"), ("Economy", "эконом"),
                    ("Эконом класс", "эконом"), ("Business", "бизнес"), ("СВ", "св")]:
    try:
        got = normalize_class(raw)
    except Exception as exc:
        got = f"упало: {exc!r}"
    check(f"класс «{raw}» → «{expect}»", got == expect, f"получено {got!r}")

XML_CLASS = SAMPLE.replace("<TransportCategoryName>Купе</TransportCategoryName>",
                           "<TransportCategoryName>Плацкартный</TransportCategoryName>")
check("класс из ответа партнёра нормализован при разборе",
      parse_reservation(XML_CLASS).fact.transport_class == "плацкарт",
      f"получено {parse_reservation(XML_CLASS).fact.transport_class!r}")

# Законная дешёвая бронь не должна выглядеть превышением из-за чужого слова.
res_pl = check_limits(db, category=Employee.CAT_STAFF, destination_city="Казань",
                      transport_type="ж/д", transport_class=normalize_class("Плацкартный"))
check("плацкарт у рядового сотрудника — в пределах лимита", res_pl["overall"] == "within",
      res_pl["overall"])
# По-настоящему незнакомое слово: не «превышение», а «проверьте вручную».
res_unknown = check_limits(db, category=Employee.CAT_STAFF, destination_city="Казань",
                           transport_type="ж/д", transport_class="Вагон-салон")
check("незнакомый класс — не превышение, а вопрос человеку",
      res_unknown["overall"] == "insufficient", res_unknown["overall"])
check("незнакомый класс виден в самой строке проверки",
      any("Вагон-салон" in (line.get("note") or "") for line in res_unknown["lines"]),
      str(res_unknown["lines"]))

print("\n=== 7. Ответ партнёра с ошибкой — это сбой, а не бронь ===")
# По контракту у ответа есть поле Errors, а данных заказа может не быть вовсе.
# Раньше это превращалось в «бронь без номеров» и в письмо администраторам каждый цикл.
ERROR_RESPONSE = """<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <GetReservationDetailsV3Response xmlns="http://www.corteos.ru/">
      <GetReservationDetailsV3Result>
        <Errors><string>Reserve not found</string></Errors>
      </GetReservationDetailsV3Result>
    </GetReservationDetailsV3Response>
  </soap:Body>
</soap:Envelope>"""
corteos._token = ("TOKEN", datetime.now() + timedelta(hours=1))
corteos._call = lambda *a, **k: ERROR_RESPONSE
before_err = db.scalar(select(Notification).order_by(Notification.id.desc()))
got_err = corteos.fetch_reservation(id_reserve=1)
check("ответ с ошибкой не превращается в бронь", got_err is None, f"получено {got_err!r}")
after_err = db.scalar(select(Notification).order_by(Notification.id.desc()))
check("на сбой партнёра письмо администраторам не уходит",
      (before_err is None and after_err is None) or after_err.id == before_err.id)

# Бронь отменили: номер поездки в ответе есть, а заказов не осталось. Применять нечего —
# иначе факт собрался бы из пустых значений, обнулил пояснение сотрудника и при
# превышении по плановым данным заново разослал письма.
EMPTY_TRIP = """<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <GetReservationDetailsV3Response xmlns="http://www.corteos.ru/">
      <GetReservationDetailsV3Result>
        <Result Name="Командировка" id_ComplexReserve="7781234" State="cancelled">
          <OuterId>42</OuterId>
          <Reserves />
        </Result>
      </GetReservationDetailsV3Result>
    </GetReservationDetailsV3Response>
  </soap:Body>
</soap:Envelope>"""
corteos._token = ("TOKEN", datetime.now() + timedelta(hours=1))
corteos._call = lambda *a, **k: EMPTY_TRIP
got_empty = corteos.fetch_reservation(id_complex=7781234)
check("поездка без единого заказа не считается бронью", got_empty is None,
      f"получено {got_empty!r}")
corteos._call = _orig_call
corteos._token = None

print("\n=== 8. Опрос: поездка применяется один раз и целиком ===")
import app.services.booking_sync as bs

settings.CORTEOS_ENABLED = True
_bs_list, _bs_fetch, _bs_apply = (corteos.list_changed_reserves, corteos.fetch_reservation,
                                  bs.apply_reservation)
fetched: list[tuple[int, int]] = []
applied: list = []

def _fake_fetch(id_reserve=0, id_complex=0):
    fetched.append((id_reserve, id_complex))
    return ParsedReservation(outer_id="42", trip_number="7781234",
                             fact=BookingFact(trip_number="7781234"), reserves=2)

# два заказа (билеты и отель) ОДНОЙ поездки в одном проходе
corteos.list_changed_reserves = lambda *a, **k: [("900001", 5550001), ("900002", 5550002)]
corteos.fetch_reservation = _fake_fetch
bs.apply_reservation = lambda _db, parsed: (applied.append(parsed) or
                                            {"matched": True, "request_id": 42, "applied": True})
try:
    bs._seen_changes.clear()
    bs.poll_and_apply(db)
    check("два заказа одной поездки применены ОДИН раз", len(applied) == 1, f"применений {len(applied)}")
    check("поездка запрошена целиком (по номеру командировки)", (0, 7781234) in fetched, str(fetched))
    fetched.clear(); applied.clear()
    bs.poll_and_apply(db)
    check("уже обработанные изменения во втором проходе не перезапрашиваются",
          fetched == [] and applied == [], f"запросов {fetched}, применений {len(applied)}")

    # Сбой на одной брони не должен срывать остальные (находка ревью).
    def _boom(_db, parsed):
        applied.append(parsed)
        if parsed.trip_number == "111":
            raise RuntimeError("партнёр прислал ерунду")
        return {"matched": True, "request_id": 1, "applied": True}

    def _fetch_two(id_reserve=0, id_complex=0):
        fetched.append((id_reserve, id_complex))
        num = "111" if id_reserve == 1 or id_complex == 111 else "222"
        return ParsedReservation(outer_id="42", trip_number=num,
                                 fact=BookingFact(trip_number=num), reserves=1)

    # Запрос поездки целиком сорвался (сеть моргнула, партнёр ответил ошибкой): изменение
    # НЕ должно считаться обработанным, иначе бронь не приедет уже никогда.
    broken = {"on": True}

    def _fetch_flaky(id_reserve=0, id_complex=0):
        fetched.append((id_reserve, id_complex))
        if id_complex and broken["on"]:
            return None
        return ParsedReservation(outer_id="42", trip_number="7781234",
                                 fact=BookingFact(trip_number="7781234"), reserves=2)

    bs.apply_reservation = lambda _db, parsed: (applied.append(parsed) or
                                                {"matched": True, "request_id": 42, "applied": True})
    corteos.fetch_reservation = _fetch_flaky
    corteos.list_changed_reserves = lambda *a, **k: [("900001", 5550001)]
    bs._seen_changes.clear(); fetched.clear(); applied.clear()
    bs.poll_and_apply(db)
    check("сорвавшийся запрос поездки: применять нечего", len(applied) == 0, f"применений {len(applied)}")
    broken["on"] = False
    fetched.clear()
    bs.poll_and_apply(db)
    check("после сбоя бронь приезжает в следующем проходе, а не теряется навсегда",
          len(applied) == 1, f"применений {len(applied)}, запросов {fetched}")

    bs.apply_reservation = _boom
    corteos.fetch_reservation = _fetch_two
    corteos.list_changed_reserves = lambda *a, **k: [("c1", 1), ("c2", 2)]
    bs._seen_changes.clear(); fetched.clear(); applied.clear()
    bs.poll_and_apply(db)
    check("сбой на одной брони не срывает обработку остальных", len(applied) == 2,
          f"обработано {len(applied)}")
finally:
    corteos.list_changed_reserves, corteos.fetch_reservation = _bs_list, _bs_fetch
    bs.apply_reservation = _bs_apply
    bs._seen_changes.clear()
settings.CORTEOS_ENABLED = False

print("\n=== 9. Переход без почты сотрудника не создаётся ===")
# Иначе сессия у поставщика открылась бы под служебной учёткой портала.
settings.CORTEOS_ENABLED = True
settings.CORTEOS_GROUP_KEY = "secret-key"
settings.CORTEOS_PORTAL_URL = "https://demo.corteos.ru"
corteos._call = lambda *a, **k: SET_RESPONSE
no_mail = _FakeReq("ж/д"); no_mail.employee_email = ""
check("нет почты командируемого — ссылки нет, наружу не ходим",
      build_sso_link(no_mail) is None, str(build_sso_link(no_mail)))
corteos._call = _orig_call
settings.CORTEOS_ENABLED = False
settings.CORTEOS_GROUP_KEY = ""
settings.CORTEOS_PORTAL_URL = ""

print("\n=== 10. Справочник типов услуг партнёра ===")
# Их справочник «Идентификаторы типов услуг»: гостиница бывает четырьмя типами, билет —
# восемью. До 31.07 знали только 1/2/3, поэтому бронь «гостиница через агента» (22) не
# считалась проживанием вовсе: стоимость мимо лимита, город не подставлялся.
def _one_reserve(kind: str, extra: str = "") -> str:
    return f"""<Root><Result><OuterId>7</OuterId><Reserves>
      <ReservationModelV3>
        <id_Reserve>1</id_Reserve>
        <id_ReserveType>{kind}</id_ReserveType>
        <DateStart>2026-03-01T14:00:00</DateStart>
        <DateEnd>2026-03-03T12:00:00</DateEnd>
        <Price>9000</Price>
        {extra}
      </ReservationModelV3>
    </Reserves></Result></Root>"""

for kind, city in ((22, "Гостиница через агента"), (20, "Сервисные апартаменты"),
                   (32, "Заказ гостиницы")):
    hotel = _one_reserve(kind, "<Hotel><SelectedHotel><HotelCity>Сочи</HotelCity></SelectedHotel></Hotel>")
    got = parse_reservation(hotel).fact
    check(f"{city} ({kind}) считается проживанием",
          got.accommodation_cost == 4500 and got.destination_city == "Сочи",
          f"получено {got.accommodation_cost} / {got.destination_city!r}")

for kind, name, expected in ((18, "Ж/д целое купе", "ж/д"), (5, "Ж/д по Европе", "ж/д"),
                             (31, "Заказ ж/д-билетов", "ж/д"),
                             (12, "Авиа групповой заказ", "авиа"), (30, "Заказ авиабилетов", "авиа")):
    got = parse_reservation(_one_reserve(kind)).fact
    check(f"{name} ({kind}) — билет вида «{expected}»",
          got.transport_type == expected and got.transport_cost == 9000,
          f"получено {got.transport_type!r} / {got.transport_cost}")

# Аэроэкспресс — проезд до аэропорта, не билет командировки: его цена не должна попадать
# в сумму, по которой сверяется лимит на билет.
aero = parse_reservation(_one_reserve(13)).fact
check("Аэроэкспресс (13) в стоимость билетов не идёт",
      aero.transport_cost is None and aero.transport_type is None,
      f"получено {aero.transport_type!r} / {aero.transport_cost}")

print("\n=== 11. Частота запросов к партнёру ===")
# Их «Введение»: больше 1 запроса в 3 секунды — блокировка выдачи данных по заказам.
# Проверяем саму паузу, в сеть не ходим.
corteos._last_call = 0.0
started = time.monotonic()
corteos._wait_turn()          # первый запрос идёт сразу — очередь свободна
first = time.monotonic() - started
corteos._wait_turn()          # второй обязан подождать
second = time.monotonic() - started - first
check("первый запрос не ждёт", first < 0.5, f"ждал {first:.2f} с")
check("второй запрос ждёт не меньше 3 секунд", second >= 3.0, f"ждал {second:.2f} с")
check("пауза не разрастается", second < 4.0, f"ждал {second:.2f} с")

db.close()
print(f"\nИтого: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
