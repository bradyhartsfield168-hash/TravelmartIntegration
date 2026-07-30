"""Разговор с платформой Демлинка (Corteos) — единственное место, знающее их протокол.

Контракт снят с машинного описания сервисов демо-среды: docs/corteos_wsdl/,
разбор человеческим языком — docs/«Corteos API — ориентир и вопросы».

Наружу отдаёт наши данные (BookingFact + PDF), про заявки и лимиты не знает —
этим занимается services/booking_sync.py.
"""
import base64
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from xml.etree import ElementTree as ET

from app.services.booking_fact import BookingFact

log = logging.getLogger("portal.corteos")

# Тип заказа: 2 — ж/д, 3 — отель, 1 — авиа. Взято из их справочника типов заказов.
RESERVE_TRANSPORT = {1: "авиа", 2: "ж/д"}
RESERVE_HOTEL = 3


@dataclass
class ParsedReservation:
    """Ответ партнёра, переложенный в наши понятия."""
    outer_id: str | None = None       # наш № заявки, который мы же и передавали
    trip_number: str | None = None    # их номер командировки — храним справочно
    fact: BookingFact = field(default_factory=BookingFact)
    pdfs: list[tuple[str, bytes]] = field(default_factory=list)


def _text(node, tag: str) -> str | None:
    """Значение вложенного тега без оглядки на пространство имён: партнёр меняет
    namespace от сервиса к сервису, а имена тегов стабильны."""
    for el in node.iter():
        if el.tag.rsplit("}", 1)[-1] == tag and (el.text or "").strip():
            return el.text.strip()
    return None


def _attr(node, name: str) -> str | None:
    """Значение атрибута у любого узла поддерева (не только у самого node) — контейнер
    командировки (`Result`) отдаёт id_ComplexReserve/State атрибутами, а не тегами;
    пространство имён у атрибутов партнёр не проставляет."""
    for el in node.iter():
        if name in el.attrib and el.attrib[name].strip():
            return el.attrib[name].strip()
    return None


def _date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.split("T")[0]).date()
    except ValueError:
        log.warning("Не разобрали дату %r", value)
        return None


def _num(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None


def _children(node, tag: str) -> list:
    return [el for el in node.iter() if el.tag.rsplit("}", 1)[-1] == tag]


def parse_reservation(xml_text: str) -> ParsedReservation:
    """Разбирает ответ GetReservationDetailsV3 в наши данные о фактической броне."""
    root = ET.fromstring(xml_text)
    result = ParsedReservation()
    result.outer_id = _text(root, "OuterId")
    # контракт: id_ComplexReserve — атрибут контейнера Result; запасной путь через тег
    # оставлен на случай, если другая версия метода отдаст его элементом.
    result.trip_number = _attr(root, "id_ComplexReserve") or _text(root, "id_ComplexReserve")

    fact = BookingFact(trip_number=result.trip_number)
    # сумма билетов копится отдельно от fact: None, пока цена не встретилась ни разу —
    # иначе отсутствующий <Price> даёт 0.0, а apply_booking_fact считает 0.0 настоящей
    # ценой (в отличие от None) и молча затирает плановую сумму, введённую сотрудником.
    transport_cost_sum: float | None = None
    for reserve in _children(root, "ReservationModelV3"):
        # мусор/нечисло в id_ReserveType не должен ронять весь разбор — как и в _num
        kind = int(_num(_text(reserve, "id_ReserveType")) or 0)
        start, end = _date(_text(reserve, "DateStart")), _date(_text(reserve, "DateEnd"))
        price = _num(_text(reserve, "Price"))

        if kind in RESERVE_TRANSPORT:
            fact.transport_type = RESERVE_TRANSPORT[kind]
            if price is not None:
                transport_cost_sum = (transport_cost_sum or 0) + price
            segments = _children(reserve, "TransportSegmentV3")
            if segments:
                first = segments[0]
                fact.destination_city = _text(first, "DestinationName")
                # класс приводим к нашим словам: у нас «купе», у них «Купе»
                category = _text(first, "TransportCategoryName")
                fact.transport_class = category.lower() if category else None
                fact.date_departure = _date(_text(first, "DepartureDate")) or start
                fact.date_arrival = _date(_text(segments[-1], "ArrivalDate")) or end
        elif kind == RESERVE_HOTEL:
            # сутки — только этого заказа: не переживают между итерациями цикла
            nights = max((end - start).days, 1) if (start and end) else 0
            hotel_city = _text(reserve, "HotelCity")
            if hotel_city and not fact.destination_city:
                fact.destination_city = hotel_city
            if price:
                # лимит на проживание считается ЗА СУТКИ, а партнёр отдаёт сумму за всё
                fact.accommodation_cost = round(price / (nights or 1), 2)
            # заказ «только отель» без билетов остаётся без дат командировки — транспорт
            # точнее (даты по вокзалу/аэропорту), поэтому отель лишь подстраховывает
            if not fact.date_departure:
                fact.date_departure = start
            if not fact.date_arrival:
                fact.date_arrival = end

    fact.transport_cost = transport_cost_sum
    result.fact = fact
    result.pdfs = _extract_pdfs(root)
    return result


def _extract_pdfs(root) -> list[tuple[str, bytes]]:
    """Достаёт билеты из поля Files: содержимое лежит в base64."""
    out: list[tuple[str, bytes]] = []
    seen: dict[str, int] = {}  # счётчик повторов базового имени — для уникальности на диске
    for i, container in enumerate(_children(root, "FileContainer"), start=1):
        payload = _text(container, "FileBase64")
        if not payload:
            continue
        extension = (_text(container, "FileExtension") or "pdf").lstrip(".")
        caption = _text(container, "Caption") or f"Билет {i}"
        base = re.sub(r'[\\/:*?"<>|]', "_", caption)[:80]
        seen[base] = seen.get(base, 0) + 1
        # первое вложение с таким именем — как раньше, повторные — с суффиксом
        name = f"{base}_{seen[base]}.{extension}" if seen[base] > 1 else f"{base}.{extension}"
        try:
            out.append((name, base64.b64decode(payload)))
        except Exception:
            log.warning("Не раскодировали вложение %r", caption)
    return out
