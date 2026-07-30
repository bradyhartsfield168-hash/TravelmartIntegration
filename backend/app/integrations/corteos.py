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
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape

from app.core.config import settings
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


# --- Разговор по сети ---------------------------------------------------------
# Библиотеку SOAP не ставим: запросов всего четыре, а лишняя зависимость на закрытом
# сервере — лишняя боль при переносе. Тот же подход, что у клиента 1С.
import urllib.error
import urllib.request
from threading import Lock

_token: tuple[str, datetime] | None = None   # (значение, до какого времени годен)
_token_lock = Lock()


def _call(url: str, action: str, body: str, *, holding_token_lock: bool = False) -> str | None:
    """Отправляет запрос и возвращает ответ. Ошибка — не исключение наружу, а None:
    сбой у партнёра не должен ронять ни опрос, ни согласование.

    `holding_token_lock=True` — вызывающий код уже держит `_token_lock` (это Login
    внутри get_token): сброс кэша токена при 401/403 тогда идёт БЕЗ повторного захвата
    лока (`threading.Lock` не реентерабелен — иначе дедлок на этой же строке). Из
    запросов к заказам (после get_token, лок уже отпущен) лок берём — это безопасно
    и не даёт свежему токену другого потока быть затёртым нашим устаревшим мнением."""
    request = urllib.request.Request(
        url, data=body.encode("utf-8"),
        headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": action})
    try:
        # проверка сертификата — штатная: адреса партнёра её проходят (проверено 30.07),
        # отключать её ради «чтобы точно заработало» нельзя — это открытая дверь для подмены
        with urllib.request.urlopen(request, timeout=settings.CORTEOS_TIMEOUT) as answer:
            return answer.read().decode("utf-8")
    except Exception as exc:
        # отказ по авторизации (наш токен партнёр больше не принимает, хотя по нашим часам
        # он ещё не истёк) — сбрасываем кэш, чтобы следующий вызов получил новый токен,
        # а не бился в ту же стену до перезапуска сервера
        if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403):
            global _token
            if holding_token_lock:
                _token = None
            else:
                with _token_lock:
                    _token = None
        # в сообщении об ошибке — только имя метода и текст исключения urllib, без URL с
        # параметрами и уж тем более без пароля: он в body, а не в exc/URL
        log.warning("Демлинк не ответил (%s): %s", action.rsplit("/", 1)[-1], exc)
        return None


def get_token() -> str | None:
    """Токен на сутки; пока не истёк — переиспользуем, чтобы не логиниться на каждый запрос."""
    global _token
    if not settings.CORTEOS_ENABLED or not settings.CORTEOS_LOGIN:
        return None
    with _token_lock:
        if _token and _token[1] > datetime.now():
            return _token[0]
        valid_until = datetime.now() + timedelta(days=1)
        body = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <Login xmlns="http://corteos.ru">
      <Email>{_xml_escape(settings.CORTEOS_LOGIN)}</Email>
      <Password>{_xml_escape(settings.CORTEOS_PASSWORD)}</Password>
      <validityDate>{valid_until.strftime('%Y-%m-%dT%H:%M:%S')}</validityDate>
    </Login>
  </soap:Body>
</soap:Envelope>"""
        answer = _call(settings.CORTEOS_AUTH_URL, "http://corteos.ru/Login", body,
                       holding_token_lock=True)
        if not answer:
            log.warning("Демлинк вернул пустой ответ на Login")
            return None
        # ответ мог быть не XML вовсе (страница ошибки прокси, обрезанное тело) — это не
        # должно ронять исключением ни get_token, ни его вызывающих (fetch_reservation,
        # list_changed_reserves зовут get_token ДО своей собственной защиты разбора)
        try:
            root = ET.fromstring(answer)
        except ET.ParseError as exc:
            log.warning("Ответ на Login не разобран: %s", exc)
            return None
        value = _text(root, "TokenValue")
        if not value:
            log.warning("Партнёр не дал токен — проверьте CORTEOS_LOGIN/CORTEOS_PASSWORD")
            return None
        # срок годности берём из ответа партнёра (DateValid) — так надёжнее нашего расчёта
        # «сутки от сейчас»: если партнёр выдаст токен короче, мы об этом узнаем и не будем
        # молча долбиться протухшим токеном до перезапуска. Свой расчёт — только запасной
        # вариант, если поля нет или оно не разобралось.
        raw_valid = _text(root, "DateValid")
        if raw_valid:
            try:
                parsed = datetime.fromisoformat(raw_valid.replace("Z", "+00:00"))
                if parsed.tzinfo is not None:
                    # партнёр вправе прислать смещение пояса (+03:00) — приводим к местному
                    # наивному времени (как datetime.now()), иначе сравнение "_token[1] >
                    # datetime.now()" упадёт TypeError'ом (aware нельзя сравнить с naive)
                    parsed = parsed.astimezone().replace(tzinfo=None)
                valid_until = parsed
            except ValueError:
                log.warning("Не разобрали DateValid=%r от партнёра — используем расчётный срок", raw_valid)
        # обновляем чуть раньше срока, чтобы не попасть в момент истечения
        _token = (value, valid_until - timedelta(minutes=10))
        return value


def fetch_reservation(id_reserve: int = 0, id_complex: int = 0) -> ParsedReservation | None:
    """Подробности заказа или всей командировки. Ноль означает «не указано»."""
    token = get_token()
    if not token:
        return None
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Header><AuthHeader xmlns="http://www.corteos.ru/"><Token>{_xml_escape(token)}</Token></AuthHeader></soap:Header>
  <soap:Body>
    <GetReservationDetailsV3 xmlns="http://www.corteos.ru/">
      <id_Reserve>{int(id_reserve)}</id_Reserve>
      <id_ComplexReserve>{int(id_complex)}</id_ComplexReserve>
    </GetReservationDetailsV3>
  </soap:Body>
</soap:Envelope>"""
    answer = _call(settings.CORTEOS_ORDERS_URL,
                   "http://www.corteos.ru/GetReservationDetailsV3", body)
    if not answer:
        log.warning("Демлинк вернул пустой ответ на GetReservationDetailsV3")
        return None
    try:
        return parse_reservation(answer)
    except ET.ParseError as exc:
        log.warning("Ответ партнёра не разобран: %s", exc)
        return None


def list_changed_reserves(hours: int = 24) -> list[int]:
    """Номера заказов, у которых за последние `hours` менялось состояние."""
    token = get_token()
    if not token:
        return []
    end = datetime.now()
    start = end - timedelta(hours=hours)
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Header><AuthHeader xmlns="http://www.corteos.ru/"><Token>{_xml_escape(token)}</Token></AuthHeader></soap:Header>
  <soap:Body>
    <GetReservesStateChangeList xmlns="http://www.corteos.ru/">
      <dateStart>{start.strftime('%Y-%m-%dT%H:%M:%S')}</dateStart>
      <dateEnd>{end.strftime('%Y-%m-%dT%H:%M:%S')}</dateEnd>
      <id_Reserve xsi:nil="true" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"/>
    </GetReservesStateChangeList>
  </soap:Body>
</soap:Envelope>"""
    answer = _call(settings.CORTEOS_ORDERS_URL,
                   "http://www.corteos.ru/GetReservesStateChangeList", body)
    if not answer:
        log.warning("Демлинк вернул пустой ответ на GetReservesStateChangeList")
        return []
    try:
        root = ET.fromstring(answer)
    except ET.ParseError as exc:
        log.warning("Список изменений не разобран: %s", exc)
        return []
    numbers = []
    for change in _children(root, "StableSimpleReserveStateChanges"):
        value = _text(change, "id_Reserve")
        if value and value.isdigit() and int(value) not in numbers:
            numbers.append(int(value))
    return numbers
