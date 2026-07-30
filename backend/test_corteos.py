# -*- coding: utf-8 -*-
"""Тесты интеграции с Демлинк (Corteos): разбор ответа, сопоставление, ссылка перехода.
Живых вызовов к партнёру НЕТ — всё на записанных образцах.
Запуск: python test_corteos.py"""
import io, sys
from datetime import date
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
check("наш номер заявки вернулся", r.outer_id == "MFO-42", f"получено {r.outer_id!r}")
check("их номер командировки сохранён", r.trip_number == "7781234", f"получено {r.trip_number!r}")
check("дата выезда", r.fact.date_departure == date(2026, 8, 10), f"получено {r.fact.date_departure}")
check("дата возвращения", r.fact.date_arrival == date(2026, 8, 12), f"получено {r.fact.date_arrival}")
check("город назначения", r.fact.destination_city == "Санкт-Петербург", f"получено {r.fact.destination_city!r}")
check("вид транспорта", r.fact.transport_type == "ж/д", f"получено {r.fact.transport_type!r}")
check("класс", r.fact.transport_class == "купе", f"получено {r.fact.transport_class!r}")
check("стоимость билетов", r.fact.transport_cost == 11800, f"получено {r.fact.transport_cost}")
check("проживание за сутки", r.fact.accommodation_cost == 7200, f"получено {r.fact.accommodation_cost}")
check("билеты вытащены", len(r.pdfs) == 2, f"получено {len(r.pdfs)}")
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

print(f"\nИтого: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
