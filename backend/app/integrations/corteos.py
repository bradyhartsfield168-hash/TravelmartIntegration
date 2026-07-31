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
from xml.sax.saxutils import escape as _xml_escape, quoteattr as _xml_attr

from app.core.config import settings
from app.services.booking_fact import BookingFact

log = logging.getLogger("portal.corteos")

# Тип заказа (id_ReserveType) — по их справочнику «Идентификаторы типов услуг»
# (вики Corteos, прочитана 31.07). Всего типов 40; берём только те, что влияют на
# проверку лимитов, — билет и проживание. Остальные (страховки, трансферы, такси,
# прочие расходы) в лимиты не входят и намеренно игнорируются.
RESERVE_TRANSPORT = {
    1: "авиа",    # Авиабилеты
    12: "авиа",   # Авиабилеты (групповой заказ)
    21: "авиа",   # Авиа по деловому проездному
    30: "авиа",   # Заказ авиабилетов
    2: "ж/д",     # Ж/д-билеты РЖД
    5: "ж/д",     # Ж/д-билеты по Европе
    18: "ж/д",    # Ж/д-билет на целое СВ/купе
    31: "ж/д",    # Заказ ж/д-билетов
}
# Аэроэкспресс (13, 19) сюда НЕ входит намеренно: это проезд до аэропорта, а не сам
# билет командировки — иначе его стоимость легла бы в сумму, по которой сверяется
# лимит на билет, и дешёвый билет выглядел бы превышением.
RESERVE_HOTEL = {
    3,    # Гостиница
    20,   # Сервисные апартаменты
    22,   # Гостиница через агента
    32,   # Заказ гостиницы
}

# Справочник типов файлов (id_FileType) у партнёра ЕСТЬ — «REST. Справочник доступных
# типов файлов» в пространстве CD их вики (прочитан 31.07): 1 счёт · 7 файл билета или
# ваучер · 10 ваучер на заселение · 12 электронный билет · 16 страховой полис · 30
# посадочный талон · 100 прочее (всего 42 значения).
# В отборе файлов он НЕ используется намеренно: страница описывает REST, а мы ходим по
# SOAP, и совпадение нумерации ничем не подтверждено. Ошибись мы в номерах — портал молча
# выбросил бы настоящие билеты и заявка осталась бы без документов, а нынешнее правило
# («билет тот, у кого есть номер билета») от нумерации не зависит вовсе.
# Сверить на живых данных в первый день; совпадёт — тогда и переходить на типы.


@dataclass
class ParsedReservation:
    """Ответ партнёра, переложенный в наши понятия."""
    outer_id: str | None = None       # наш № заявки, который мы же и передавали
    trip_number: str | None = None    # их номер командировки — храним справочно
    fact: BookingFact = field(default_factory=BookingFact)
    pdfs: list[tuple[str, bytes]] = field(default_factory=list)
    reserves: int = 0                 # сколько заказов пришло — 0 и без номеров = сбой партнёра
    errors: list[str] = field(default_factory=list)   # поле Errors из их ответа


# Слова партнёра → наши слова из справочника лимитов (services/limits.py). Без этого
# законная дешёвая бронь («Плацкартный», «Economy») выглядела бы превышением: неизвестный
# класс получал высший ранг. Незнакомое слово НЕ подгоняем — limits пометит его
# «проверьте вручную» и запишет значение в журнал.
CLASS_SYNONYMS = {
    "плацкартный": "плацкарт", "общий": "сидячий", "сидячий вагон": "сидячий",
    "купейный": "купе", "спальный": "св", "мягкий": "св", "sv": "св",
    "economy": "эконом", "econom": "эконом", "comfort": "комфорт", "business": "бизнес",
}


def normalize_class(value: str | None) -> str | None:
    """Класс билета в наших словах: «Плацкартный» → «плацкарт», «Эконом класс» → «эконом»."""
    v = (value or "").strip().lower().replace("ё", "е")
    for tail in (" класс", "-класс", " class"):
        if v.endswith(tail):
            v = v[:-len(tail)].strip()
    return CLASS_SYNONYMS.get(v, v) or None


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
    reserves = _children(root, "ReservationModelV3")
    result.reserves = len(reserves)
    result.errors = _errors(root)
    for reserve in reserves:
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
                # класс приводим к нашим словам: у нас «купе», у них «Купейный»
                fact.transport_class = normalize_class(_text(first, "TransportCategoryName"))
                fact.date_departure = _date(_text(first, "DepartureDate")) or start
                fact.date_arrival = _date(_text(segments[-1], "ArrivalDate")) or end
        elif kind in RESERVE_HOTEL:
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


def _errors(root) -> list[str]:
    """Тексты из поля Errors: у одних методов это <string>, у других атрибут Text."""
    out = []
    for node in _children(root, "Errors"):
        for el in node.iter():
            for value in ((el.text or "").strip(), (el.get("Text") or "").strip()):
                if value:
                    out.append(value)
    return out


def _extract_pdfs(root) -> list[tuple[str, bytes]]:
    """Достаёт БИЛЕТЫ из поля Files: содержимое лежит в base64.

    Отсеиваем лишнее, иначе в папке заявки (её видят руководитель отдела и HR) окажется
    скан паспорта сотрудника, а лишние файлы ещё и ломают раскладку «отправление/прибытие»:
      • IsTravellerDocument=true — документы путешественника (паспорт, виза) не наши;
      • одно и то же вложение партнёр отдаёт и у поездки, и у заказа — дедуп по id_File;
      • если хоть у одного файла есть номер билета (TickNum) — берём только такие,
        отбрасывая ваучеры и счета.
    ponytail: отбор идёт по номеру билета, а не по типу файла — почему именно так,
    написано у справочника типов выше. В первый день с живым доступом свериться:
    появляется ли TickNum у ж/д билетов (если нет — правило отключить) и совпадает ли
    нумерация типов с их справочником (совпадёт — отбор можно перевести на типы).
    """
    out: list[tuple[str, bytes]] = []
    seen: dict[str, int] = {}  # счётчик повторов базового имени — для уникальности на диске
    seen_files: set[str] = set()
    containers = [c for c in _children(root, "FileContainer")
                  if (_text(c, "IsTravellerDocument") or "").lower() != "true"]
    if any(_text(c, "TickNum") for c in containers):
        containers = [c for c in containers if _text(c, "TickNum")]
    for i, container in enumerate(containers, start=1):
        payload = _text(container, "FileBase64")
        if not payload:
            continue
        # ключ повтора: номер файла у партнёра, а если его нет — подпись и само содержимое
        key = _text(container, "id_File") or f"{_text(container, 'Caption')}|{payload[:200]}"
        if key in seen_files:
            continue
        seen_files.add(key)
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
import time
import urllib.error
import urllib.request
from threading import Lock, RLock

_token: tuple[str, datetime] | None = None   # (значение, до какого времени годен)
# RLock, а не Lock: сброс кэша при 401 бывает и изнутри get_token, который лок уже держит.
_token_lock = RLock()

# Партнёр ограничивает частоту: «не следует превышать 1 запрос в 3 секунды», за превышение
# он БЛОКИРУЕТ выдачу данных по заказам (их документация, раздел «Введение», прочитана
# 31.07). Пауза стоит здесь, в единственной точке выхода в сеть, — тогда её не обойдёт ни
# один из методов, включая будущие. Без неё опрос с несколькими изменениями выдаёт десяток
# запросов подряд и нарывается на блокировку с первого же прохода.
_RATE_LIMIT_SECONDS = 3.0
_rate_lock = Lock()
_last_call = 0.0     # time.monotonic() последнего запроса; monotonic не зависит от часов


def _wait_turn() -> None:
    """Держит паузу между запросами к партнёру. Ждёт молча — вызывающему знать не нужно.

    ponytail: очередь общая на весь процесс, поэтому переход сотрудника (нажал кнопку и
    ждёт) может простоять до 3 секунд за фоновым опросом. Терпимо: опрос раз в 5 минут,
    и на живом доступе это станет видно сразу. Если начнёт мешать — разнести на две
    очереди (человек важнее фона) или притормаживать только опрос.
    """
    global _last_call
    with _rate_lock:
        wait = _RATE_LIMIT_SECONDS - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()


def _call(url: str, action: str, body: str) -> str | None:
    """Отправляет запрос и возвращает ответ. Ошибка — не исключение наружу, а None:
    сбой у партнёра не должен ронять ни опрос, ни согласование."""
    _wait_turn()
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
        # а не бился в ту же стену до перезапуска сервера.
        # 500 сюда входит намеренно: по их «Введению» просроченный токен отдаётся именно
        # пятисоткой с SOAP-исключением, а не 401. Лишний сброс безвреден — следующий
        # вызов просто зайдёт по Login заново; невыполненный означал бы, что портал слеп
        # до перезапуска.
        if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403, 500):
            global _token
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
        answer = _call(settings.CORTEOS_AUTH_URL, "http://corteos.ru/Login", body)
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
        parsed = parse_reservation(answer)
    except ET.ParseError as exc:
        log.warning("Ответ партнёра не разобран: %s", exc)
        return None
    if not parsed.reserves:
        # Ни одного заказа: либо сбой на их стороне (у ответа есть поле Errors, а данных
        # может не быть вовсе), либо бронь отменили. И в том, и в другом случае применять
        # нечего — иначе факт собрался бы из пустых значений, обнулил пояснение сотрудника
        # и при превышении по плановым данным заново разослал письма; а «бронь без номеров»
        # ещё и слала письмо администраторам каждый цикл опроса.
        log.warning("В ответе партнёра нет ни одного заказа (заказ %s, поездка %s)%s",
                    id_reserve, id_complex,
                    ": " + "; ".join(parsed.errors) if parsed.errors else "")
        return None
    return parsed


def list_changed_reserves(hours: int = 24) -> list[tuple[str, int]]:
    """Изменения состояния заказов за последние `hours`: пары (ключ изменения, № заказа).

    Ключ нужен вызывающему, чтобы не разбирать одно и то же изменение в каждом проходе."""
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
    changes: list[tuple[str, int]] = []
    for change in _children(root, "StableSimpleReserveStateChanges"):
        # по контракту (endcustomer.wsdl, тип StableSimpleReserveStateChanges) id_Reserve —
        # АТРИБУТ узла; вложенным тегом лежит только id_Change. Пока номер читался тегом,
        # список изменений всегда выходил пустым и опрос молча не находил ничего.
        value = (change.get("id_Reserve") or "").strip()
        if not value.isdigit():
            continue
        # ключ изменения: их id_Change, а если его нет — номер заказа и время изменения
        key = _text(change, "id_Change") or f"{value}@{change.get('DateChanged') or ''}"
        changes.append((key, int(value)))
    return changes


# --- Переход сотрудника к поставщику -----------------------------------------
# Смысл: сотрудник заполняет данные ОДИН РАЗ у нас, к поставщику попадает залогиненным
# и с готовым маршрутом — остаётся выбрать поезд или рейс. Обратной дорогой по тому же
# OuterId к нам приезжает бронь.
#
# Авторизация здесь НЕ логин с паролем, а ключ группы (id_Group + GroupSecurityKey),
# который выдаёт партнёр. Без него стенд отвечает «Security key validation exception».
#
# В контракте (sso.wsdl, SetAuthHeader) у операции Set объявлен ЕЩЁ и SOAP-заголовок
# с Login/Password — мы его не шлём. Это не догадка: 30.07 демо-стенд принял наш запрос
# БЕЗ этого заголовка и ответил именно «Security key validation exception» (т.е. дошёл
# до проверки ключа группы, а не отверг запрос раньше из-за отсутствия заголовка) —
# живое доказательство, что для Set заголовок не обязателен, ключа группы достаточно.


def build_sso_request(outer_id: str, origin: str, destination: str,
                      date_start: date, date_end: date,
                      employee_name: str, employee_email: str) -> str:
    """Собирает запрос на создание перехода. Вынесено отдельно, чтобы проверять
    сборку без обращения к партнёру.

    По контракту (docs/corteos_wsdl/sso.wsdl, тип Person) ФИО — АТРИБУТЫ узла <Person>,
    не вложенные теги: LastName/FirstName/MiddleName объявлены в XSD как s:attribute,
    а не s:element. Схема заодно требует у Person атрибуты Gender и DateBirth — но этих
    данных мы не собираем (в справочнике сотрудников их нет), а сервис перехода — обычный
    ASMX (XmlSerializer), который в таких случаях обычно не валидирует XSD строго и просто
    берёт значения по умолчанию для отсутствующих атрибутов. Если партнёр начнёт эти поля
    реально требовать — добавить, когда появится источник данных (пол/дата рождения).

    У Account (тип AccountDetails) в контракте, кроме атрибутов id_Group/GroupSecurityKey/
    Email, есть ещё дочерние поля: id_Role (в XSD обязательный, но nillable — можно слать
    nil) и PersonToCreate (необязательный, второй способ передать данные персоны прямо
    сюда). Мы их не шлём — вероятно, безвредно (Email+AccountDetails уже задаёт, к какому
    аккаунту привязать переход), но не проверено вживую. В день получения ключа группы —
    первым делом проверить, не ругается ли Set на отсутствие id_Role.
    """
    parts = (employee_name or "").split()
    last, first, middle = (parts + ["", "", ""])[:3]
    return f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <Set xmlns="https://sso.corteos.ru/">
      <request>
        <OuterId>{_xml_escape(outer_id)}</OuterId>
        <CurrentRoute>
          <Origin>{_xml_escape(origin)}</Origin>
          <Destination>{_xml_escape(destination)}</Destination>
          <DepartureDate>{date_start.isoformat()}T00:00:00</DepartureDate>
          <ReturnDate>{date_end.isoformat()}T00:00:00</ReturnDate>
        </CurrentRoute>
        <Persons>
          <Person LastName={_xml_attr(last)} FirstName={_xml_attr(first)} MiddleName={_xml_attr(middle)}/>
        </Persons>
        <AccountDetails id_Group="{settings.CORTEOS_GROUP_ID}"
                        GroupSecurityKey={_xml_attr(settings.CORTEOS_GROUP_KEY)}
                        Email={_xml_attr(employee_email)}/>
      </request>
    </Set>
  </soap:Body>
</soap:Envelope>"""


def build_sso_link(req) -> str | None:
    """Ссылка, по которой сотрудник попадает к поставщику с готовым маршрутом.
    None — интеграция выключена, нет ключа группы или партнёр не ответил."""
    if req is None or not settings.CORTEOS_ENABLED or not settings.CORTEOS_GROUP_KEY:
        return None
    if not (req.employee_email or "").strip():
        # без почты командируемого переход открылся бы под служебной учёткой портала —
        # чужая сессия у поставщика. Честнее отказать: карточка покажет «переход недоступен».
        log.warning("Заявка %s: у командируемого нет почты — переход не создаём", req.id)
        return None
    if settings.CORTEOS_SSO_URL.lower().startswith("http://"):
        # В запросе уходит ключ договора (GroupSecurityKey) открытым текстом. Демо-стенд
        # партнёра живёт только на http, поэтому не запрещаем — но в бою это должно быть
        # видно в журнале, а не тихо работать умолчанием.
        log.warning("Переход к поставщику идёт по незащищённому http (%s): ключ договора "
                    "передаётся открыто — запросите у партнёра https-адрес",
                    settings.CORTEOS_SSO_URL)
    body = build_sso_request(
        # Точка отправления зашита: компания московская, все командировки считаются
        # «из Москвы» — то же допущение уже сделано в проверке лимитов (origin_city
        # по умолчанию «Москва»). Появятся региональные сотрудники — брать из справочника.
        outer_id=str(req.id), origin="Москва", destination=req.destination_city,
        date_start=req.date_start, date_end=req.date_end,
        employee_name=req.employee_name, employee_email=req.employee_email)
    answer = _call(settings.CORTEOS_SSO_URL, "https://sso.corteos.ru/Set", body)
    if not answer:
        return None
    try:
        key = _text(ET.fromstring(answer), "CorteosId")
    except ET.ParseError as exc:
        log.warning("Ответ партнёра на переход не разобран: %s", exc)
        return None
    if not key:
        log.warning("Партнёр не вернул ключ перехода по заявке %s", req.id)
        return None
    # Формат ссылки — из их документации: portalId и необязательный jumpTo
    # (/Rail — ж/д, /Avia — авиабилеты).
    jump = "/Avia" if (req.transport_type or "").lower() == "авиа" else "/Rail"
    return (f"{settings.CORTEOS_PORTAL_URL.rstrip('/')}"
            f"/mods/ssoentrance/go/?portalId={key}&jumpTo={jump}")
