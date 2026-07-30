# Интеграция с Демлинк (Corteos): переход с предзаполнением + чтение брони — план работ

> **Для агентов:** ОБЯЗАТЕЛЬНЫЙ ПОД-НАВЫК: `superpowers:subagent-driven-development`
> (рекомендуется) либо `superpowers:executing-plans`. Шаги помечены чекбоксами `- [ ]`.

**Цель:** портал сам передаёт свой номер заявки при переходе к поставщику и по этому же
номеру получает обратно бронь — даты, город, класс, стоимость и PDF-билеты, — а лимиты
пересчитываются по фактическим данным.

**Как устроено:** один файл знает протокол партнёра (`integrations/corteos.py`), другой —
что делать с полученным (`services/booking_sync.py`). Фактические данные уходят в готовую
точку входа `services/booking_fact.py::apply_booking_fact`, её не трогаем. Связка «заявка ↔
бронь» — поле `OuterId`, куда портал кладёт номер своей заявки.

**Стек:** Python 3.12, FastAPI, SQLAlchemy, SQLite; запросы — `urllib` из стандартной
библиотеки (в проекте так же сделаны клиенты 1С и почты; библиотеку SOAP не ставим —
запросов всего четыре и они простые). Фронтенд — React + TypeScript + Ant Design.

Спека: `docs/superpowers/specs/2026-07-30-corteos-api-design.md`.
Контракт партнёра: `docs/corteos_wsdl/` + `docs/Corteos API — ориентир и вопросы.md`.

## Общие требования (действуют в каждой задаче)

- Комментарии и тексты интерфейса — **на русском**. Секреты — только в `.env`, никогда в коде.
- **Три сервиса партнёра — три разных пространства имён.** Перепутать = «Сервер не распознал
  значение заголовка SOAPAction». Точные значения:
  - авторизация: namespace `http://corteos.ru`, SOAPAction `http://corteos.ru/Login`;
  - заказы: namespace `http://www.corteos.ru/` (с `www` и слэшем!),
    SOAPAction `http://www.corteos.ru/GetReservationDetailsV3`;
  - переход (SSO): namespace `https://sso.corteos.ru/`, SOAPAction `https://sso.corteos.ru/Set`.
- Внешняя система **никогда не роняет процесс согласования**: любой сбой — запись в журнал
  (`logging.getLogger("portal.corteos")`), заявка живёт дальше на плановых данных.
- Тесты — отдельные скрипты со счётчиком OK/FAIL, **не pytest** (в проекте одиннадцать таких).
  Запуск из папки `backend`:
  ```powershell
  $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
  & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_corteos.py
  ```
  `PYTHONIOENCODING=utf-8` обязателен — иначе падение на символе `→`.
- Живых вызовов к партнёру в тестах быть не должно: учётки нет, а стенд чужой.
  Всё проверяется на записанных образцах ответов.
- Коммит после каждой задачи, ветка одна на всю работу.

---

## Файлы

| Файл | Ответственность |
|---|---|
| `backend/app/integrations/corteos.py` | **создать.** Протокол партнёра: токен, три запроса, разбор ответа, сборка ссылки перехода. Про заявки и лимиты не знает. |
| `backend/app/services/booking_sync.py` | **создать.** Найти заявку по `OuterId`, применить факт, приложить билеты, при неудаче — письмо администратору. Про SOAP не знает. |
| `backend/tests_data/corteos/reservation_v3.xml` | **создать.** Образец ответа заказа для тестов. |
| `backend/test_corteos.py` | **создать.** Тест разбора, сопоставления и сборки ссылки. |
| `backend/app/services/pdf_service.py` | сюда переезжает `_attach_pdfs` из `mail_reader.py` под именем `attach_ticket_pdfs`. |
| `backend/app/integrations/mail_reader.py` | вызывает переехавшую функцию вместо своей приватной. |
| `backend/app/core/config.py` + `backend/.env.example` | настройки `CORTEOS_*`. |
| `backend/app/api/requests.py` | эндпоинт `POST /api/requests/{id}/provider-link`. |
| `backend/app/main.py` | фоновый опрос рядом с опросом почты. |
| `frontend/src/pages/RequestDetail.tsx` | кнопка «Перейти к поставщику» в карточке. |
| `frontend/src/pages/RequestNew.tsx` | кнопка перехода убирается, остаётся подсказка. |
| `backend/app/integrations/travelmart.py` | **удалить** — заглушка вела данные мимо проверки лимитов. |

---

### Задача 1: разбор ответа заказа

**Файлы:**
- Создать: `backend/app/integrations/corteos.py`
- Создать: `backend/tests_data/corteos/reservation_v3.xml`
- Создать: `backend/test_corteos.py`

**Интерфейсы:**
- Использует: `BookingFact` из `app.services.booking_fact` (готова, поля: `trip_number`,
  `date_departure`, `date_arrival`, `destination_city`, `transport_type`, `transport_class`,
  `transport_cost`, `accommodation_cost`).
- Даёт следующим задачам:
  ```python
  @dataclass
  class ParsedReservation:
      outer_id: str | None          # наш № заявки, который вернул партнёр
      trip_number: str | None       # их id_ComplexReserve — храним справочно
      fact: BookingFact
      pdfs: list[tuple[str, bytes]] # (имя файла, содержимое) — билеты из поля Files

  def parse_reservation(xml_text: str) -> ParsedReservation: ...
  ```

- [ ] **Шаг 1: положить образец ответа**

Создать `backend/tests_data/corteos/reservation_v3.xml`. Поля взяты из машинного описания
партнёра (`docs/corteos_wsdl/endcustomer.wsdl`), содержимое — командировка Москва → Санкт-Петербург:

```xml
<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <GetReservationDetailsV3Response xmlns="http://www.corteos.ru/">
      <GetReservationDetailsV3Result>
        <Result>
          <OuterId>MFO-42</OuterId>
          <id_ComplexReserve>7781234</id_ComplexReserve>
          <State>finished</State>
          <Files>
            <FileContainer>
              <Caption>Билет Москва - Санкт-Петербург</Caption>
              <FileExtension>pdf</FileExtension>
              <FileBase64>JVBERi0xLjQK</FileBase64>
              <TickNum>71234567890123</TickNum>
            </FileContainer>
            <FileContainer>
              <Caption>Билет Санкт-Петербург - Москва</Caption>
              <FileExtension>pdf</FileExtension>
              <FileBase64>JVBERi0xLjQK</FileBase64>
              <TickNum>71234567890124</TickNum>
            </FileContainer>
          </Files>
          <Reserves>
            <ReservationModelV3>
              <id_Reserve>5550001</id_Reserve>
              <id_ReserveType>2</id_ReserveType>
              <DateStart>2026-08-10T07:30:00</DateStart>
              <DateEnd>2026-08-12T21:15:00</DateEnd>
              <Price>11800</Price>
              <Currency>RUB</Currency>
              <Passengers>
                <Passenger>
                  <LastName>Виноградов</LastName>
                  <FirstName>Алексей</FirstName>
                  <SurName>Евгеньевич</SurName>
                </Passenger>
              </Passengers>
              <Transport>
                <SelectedTransport>
                  <TransportSegmentV3>
                    <Number>004А</Number>
                    <OriginName>Москва</OriginName>
                    <DestinationName>Санкт-Петербург</DestinationName>
                    <DepartureDate>2026-08-10</DepartureDate>
                    <ArrivalDate>2026-08-10</ArrivalDate>
                    <TransportCategoryName>Купе</TransportCategoryName>
                    <SegmentPrice>5900</SegmentPrice>
                  </TransportSegmentV3>
                  <TransportSegmentV3>
                    <Number>003А</Number>
                    <OriginName>Санкт-Петербург</OriginName>
                    <DestinationName>Москва</DestinationName>
                    <DepartureDate>2026-08-12</DepartureDate>
                    <ArrivalDate>2026-08-12</ArrivalDate>
                    <TransportCategoryName>Купе</TransportCategoryName>
                    <SegmentPrice>5900</SegmentPrice>
                  </TransportSegmentV3>
                </SelectedTransport>
              </Transport>
            </ReservationModelV3>
            <ReservationModelV3>
              <id_Reserve>5550002</id_Reserve>
              <id_ReserveType>3</id_ReserveType>
              <DateStart>2026-08-10T14:00:00</DateStart>
              <DateEnd>2026-08-12T12:00:00</DateEnd>
              <Price>14400</Price>
              <Currency>RUB</Currency>
              <Hotel>
                <SelectedHotel>
                  <HotelCountry>Россия</HotelCountry>
                  <HotelCity>Санкт-Петербург</HotelCity>
                  <HotelName>Октябрьская</HotelName>
                  <RoomName>Стандарт</RoomName>
                </SelectedHotel>
              </Hotel>
            </ReservationModelV3>
          </Reserves>
        </Result>
      </GetReservationDetailsV3Result>
    </GetReservationDetailsV3Response>
  </soap:Body>
</soap:Envelope>
```

⚠️ В образце намеренно два заказа: билеты (`id_ReserveType` = 2) и отель (3). Разбор обязан
разложить их по разным полям — цену билетов в `transport_cost`, цену проживания **за сутки**
в `accommodation_cost` (лимит по проживанию считается за сутки: 14 400 ₽ за 2 ночи = 7 200 ₽).

- [ ] **Шаг 2: написать падающий тест**

Создать `backend/test_corteos.py`:

```python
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

print(f"\nИтого: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Шаг 3: убедиться, что тест падает**

```powershell
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
& 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_corteos.py
```
Ожидается: `ModuleNotFoundError: No module named 'app.integrations.corteos'`.

- [ ] **Шаг 4: написать разбор**

Создать `backend/app/integrations/corteos.py`:

```python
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
    result.trip_number = _text(root, "id_ComplexReserve")

    fact = BookingFact(trip_number=result.trip_number)
    nights = 0
    for reserve in _children(root, "ReservationModelV3"):
        kind = int(_text(reserve, "id_ReserveType") or 0)
        start, end = _date(_text(reserve, "DateStart")), _date(_text(reserve, "DateEnd"))
        price = _num(_text(reserve, "Price"))

        if kind in RESERVE_TRANSPORT:
            fact.transport_type = RESERVE_TRANSPORT[kind]
            fact.transport_cost = (fact.transport_cost or 0) + (price or 0)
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
            if start and end:
                nights = max((end - start).days, 1)
            hotel_city = _text(reserve, "HotelCity")
            if hotel_city and not fact.destination_city:
                fact.destination_city = hotel_city
            if price:
                # лимит на проживание считается ЗА СУТКИ, а партнёр отдаёт сумму за всё
                fact.accommodation_cost = round(price / (nights or 1), 2)

    result.fact = fact
    result.pdfs = _extract_pdfs(root)
    return result


def _extract_pdfs(root) -> list[tuple[str, bytes]]:
    """Достаёт билеты из поля Files: содержимое лежит в base64."""
    out: list[tuple[str, bytes]] = []
    for i, container in enumerate(_children(root, "FileContainer"), start=1):
        payload = _text(container, "FileBase64")
        if not payload:
            continue
        extension = (_text(container, "FileExtension") or "pdf").lstrip(".")
        caption = _text(container, "Caption") or f"Билет {i}"
        name = re.sub(r'[\\/:*?"<>|]', "_", caption)[:80] + f".{extension}"
        try:
            out.append((name, base64.b64decode(payload)))
        except Exception:
            log.warning("Не раскодировали вложение %r", caption)
    return out
```

- [ ] **Шаг 5: убедиться, что тест проходит**

Команда из шага 3. Ожидается: 12 строк `[OK]`, `Итого: OK=12, FAIL=0`.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/integrations/corteos.py backend/tests_data/corteos/reservation_v3.xml backend/test_corteos.py
git commit -m "feat(Демлинк): разбор ответа заказа в наши данные о фактической броне"
```

---

### Задача 2: запросы к партнёру и настройки

**Файлы:**
- Изменить: `backend/app/integrations/corteos.py` (дописать сетевую часть)
- Изменить: `backend/app/core/config.py` (в конец класса `Settings`, перед `model_config`)
- Изменить: `backend/.env.example`
- Изменить: `backend/test_corteos.py` (блок 2)

**Интерфейсы:**
- Использует: `parse_reservation` из задачи 1, `settings` из `app.core.config`.
- Даёт следующим задачам:
  ```python
  def fetch_reservation(id_reserve: int = 0, id_complex: int = 0) -> ParsedReservation | None
  def list_changed_reserves(hours: int = 24) -> list[int]   # список id_Reserve
  ```
  Обе при `CORTEOS_ENABLED=false` возвращают `None` / `[]` и в сеть не ходят.

- [ ] **Шаг 1: добавить настройки**

В `backend/app/core/config.py`, перед строкой `model_config = SettingsConfigDict(...)`:

```python
    # --- Демлинк (платформа Corteos): чтение брони и переход с предзаполнением ---
    # Пока CORTEOS_ENABLED=false портал в сеть не ходит вовсе. Для включения нужны от
    # партнёра ДВЕ вещи: учётка на чтение (LOGIN/PASSWORD) и ключ группы для перехода
    # (GROUP_ID/GROUP_KEY). Адреса ниже — демо-среда, они же указаны в их документации.
    CORTEOS_ENABLED: bool = False
    CORTEOS_AUTH_URL: str = "https://stage1.corteos.ru/XmlGate/V3/Authorization.asmx"
    CORTEOS_ORDERS_URL: str = "https://stage1.corteos.ru/XmlGate/EndCustomer/EndCustomerAPI.asmx"
    CORTEOS_SSO_URL: str = "http://test.sso.corteos.ru/XmlGate/DataService.asmx"
    CORTEOS_PORTAL_URL: str = ""        # адрес личного кабинета: на него ведёт ссылка перехода
    CORTEOS_LOGIN: str = ""             # почта учётной записи — только в .env
    CORTEOS_PASSWORD: str = ""          # пароль — только в .env
    CORTEOS_GROUP_ID: int = 0           # id_Group от партнёра
    CORTEOS_GROUP_KEY: str = ""         # GroupSecurityKey — только в .env
    CORTEOS_POLL_SECONDS: int = 300     # как часто спрашивать об изменениях
    CORTEOS_TIMEOUT: int = 30
```

Те же строки (без значений паролей) дописать в `backend/.env.example`:

```
# --- Демлинк (Corteos). Выключено, пока партнёр не дал доступы ---
CORTEOS_ENABLED=false
CORTEOS_LOGIN=
CORTEOS_PASSWORD=
CORTEOS_GROUP_ID=0
CORTEOS_GROUP_KEY=
CORTEOS_PORTAL_URL=
```

- [ ] **Шаг 2: написать падающий тест**

Дописать в `backend/test_corteos.py` перед итоговой строкой:

```python
print("\n=== 2. Выключатель ===")
from app.core.config import settings
from app.integrations import corteos
settings.CORTEOS_ENABLED = False
check("при выключенной интеграции заказ не запрашивается", corteos.fetch_reservation(id_complex=1) is None)
check("при выключенной интеграции список изменений пуст", corteos.list_changed_reserves() == [])
```

- [ ] **Шаг 3: убедиться, что тест падает**

Команда из задачи 1, шаг 3. Ожидается: `AttributeError: module 'app.integrations.corteos'
has no attribute 'fetch_reservation'`.

- [ ] **Шаг 4: дописать сетевую часть**

В конец `backend/app/integrations/corteos.py`:

```python
# --- Разговор по сети ---------------------------------------------------------
# Библиотеку SOAP не ставим: запросов всего четыре, а лишняя зависимость на закрытом
# сервере — лишняя боль при переносе. Тот же подход, что у клиента 1С.
import ssl
import urllib.request
from threading import Lock

_token: tuple[str, datetime] | None = None   # (значение, до какого времени годен)
_token_lock = Lock()

# У демо-стенда сертификат бывает самоподписанным. Для боевого адреса проверку вернуть.
_SSL = ssl.create_default_context()
_SSL.check_hostname = False
_SSL.verify_mode = ssl.CERT_NONE


def _call(url: str, action: str, body: str) -> str | None:
    """Отправляет запрос и возвращает ответ. Ошибка — не исключение наружу, а None:
    сбой у партнёра не должен ронять ни опрос, ни согласование."""
    request = urllib.request.Request(
        url, data=body.encode("utf-8"),
        headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": action})
    try:
        with urllib.request.urlopen(request, timeout=settings.CORTEOS_TIMEOUT, context=_SSL) as answer:
            return answer.read().decode("utf-8")
    except Exception as exc:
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
      <Email>{settings.CORTEOS_LOGIN}</Email>
      <Password>{settings.CORTEOS_PASSWORD}</Password>
      <validityDate>{valid_until.strftime('%Y-%m-%dT%H:%M:%S')}</validityDate>
    </Login>
  </soap:Body>
</soap:Envelope>"""
        answer = _call(settings.CORTEOS_AUTH_URL, "http://corteos.ru/Login", body)
        if not answer:
            return None
        value = _text(ET.fromstring(answer), "TokenValue")
        if not value:
            log.warning("Партнёр не дал токен — проверьте CORTEOS_LOGIN/CORTEOS_PASSWORD")
            return None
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
  <soap:Header><AuthHeader xmlns="http://www.corteos.ru/"><Token>{token}</Token></AuthHeader></soap:Header>
  <soap:Body>
    <GetReservationDetailsV3 xmlns="http://www.corteos.ru/">
      <id_Reserve>{id_reserve}</id_Reserve>
      <id_ComplexReserve>{id_complex}</id_ComplexReserve>
    </GetReservationDetailsV3>
  </soap:Body>
</soap:Envelope>"""
    answer = _call(settings.CORTEOS_ORDERS_URL,
                   "http://www.corteos.ru/GetReservationDetailsV3", body)
    if not answer:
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
  <soap:Header><AuthHeader xmlns="http://www.corteos.ru/"><Token>{token}</Token></AuthHeader></soap:Header>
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
```

В начало файла к импортам добавить `timedelta`:

```python
from datetime import date, datetime, timedelta
```

и после импорта `BookingFact`:

```python
from app.core.config import settings
```

- [ ] **Шаг 5: убедиться, что тест проходит**

Команда из задачи 1, шаг 3. Ожидается: `Итого: OK=14, FAIL=0`.

- [ ] **Шаг 6: проверить, что связь со стендом жива**

```powershell
& 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' check_corteos.py
```
Ожидается: три строки `✅ отвечает` и предупреждение, что учётка не задана. Живого входа
не будет, пока партнёр не даст доступы — это нормально.

- [ ] **Шаг 7: коммит**

```bash
git add backend/app/integrations/corteos.py backend/app/core/config.py backend/.env.example backend/test_corteos.py
git commit -m "feat(Демлинк): запросы к их сервису — токен, изменения, подробности заказа"
```

---

### Задача 3: складывание билетов — общая функция вместо приватной

**Файлы:**
- Изменить: `backend/app/services/pdf_service.py` (в конец файла)
- Изменить: `backend/app/integrations/mail_reader.py:181-235`

**Интерфейсы:**
- Даёт следующим задачам: `attach_ticket_pdfs(db: Session, req: Request, pdfs: list[tuple[str, bytes]]) -> int`
  — сохраняет файлы в папку заявки и заводит записи «билет отправление / билет прибытие».

Почему переезд: сейчас это приватная `_attach_pdfs` внутри чтения почты. С появлением второго
вызывающего (синхронизация с партнёром) прятать её внутри чтения почты стало неверно —
иначе новый модуль лез бы в приватности чужого.

- [ ] **Шаг 1: перенести функцию**

В конец `backend/app/services/pdf_service.py` добавить (тело — дословно из
`mail_reader._attach_pdfs`, изменены только имя и место):

```python
def attach_ticket_pdfs(db, req, pdfs: list[tuple[str, bytes]]) -> int:
    """Сохраняет присланные PDF в папку заявки и заводит записи файлов.
    Если ровно 2 билета — раскладывает по «отправление/прибытие» правилом маршрута.

    Общая для двух источников: чтение почты и данные от партнёра по API.
    """
    if not pdfs:
        return 0
    from app.models.models import FileRecord
    from app.api.files import _safe_name, _replace_file_record
    from app.services.excel_service import STORAGE_DIR   # тот же источник, что у mail_reader

    dirp = STORAGE_DIR / "requests" / str(req.id)
    dirp.mkdir(parents=True, exist_ok=True)
    saved_paths: list[Path] = []
    for name, content in pdfs:
        path = dirp / _safe_name(name)
        path.write_bytes(content)
        saved_paths.append(path)

    if len(saved_paths) == 2:
        dep, arr = saved_paths[0], saved_paths[1]
        try:
            # то же правило, что при ручной загрузке: какой билет «туда», какой «обратно»
            pair = analyze_pair(str(saved_paths[0]), str(saved_paths[1]))
            if not pair.outbound_is_first:
                dep, arr = saved_paths[1], saved_paths[0]
        except Exception as exc:
            log.warning("Не разобрали пару билетов, оставляем в порядке получения: %s", exc)
        _replace_file_record(db, req, FileRecord.PDF_DEPARTURE, dep, dep.name)
        _replace_file_record(db, req, FileRecord.PDF_ARRIVAL, arr, arr.name)
    else:
        # нестандартное число вложений — сохраняем как «отправление», остальное просто в папке
        _replace_file_record(db, req, FileRecord.PDF_DEPARTURE,
                             saved_paths[0], saved_paths[0].name)
    return len(saved_paths)
```

⚠️ Проверить, что в `pdf_service.py` есть `log` (если нет — добавить `import logging` и
`log = logging.getLogger("portal.pdf")`). Каталог хранилища берётся из `excel_service.STORAGE_DIR`
— ровно тот же источник, что у `mail_reader._request_dir`, своего пути не выдумывать.
Функция `_request_dir` в `mail_reader.py` после переезда остаётся: её зовут другие места файла.

- [ ] **Шаг 2: убрать старую функцию и позвать новую**

В `backend/app/integrations/mail_reader.py` удалить `_attach_pdfs` целиком, а вызов в
`poll_and_attach` заменить на:

```python
from app.services.pdf_service import attach_ticket_pdfs
...
attached = attach_ticket_pdfs(db, req, mail.pdfs)
```

(точное место вызова — найти по слову `_attach_pdfs`; других вызывающих нет).

- [ ] **Шаг 3: проверить, что ничего не сломалось**

```powershell
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
& 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_booking_fact.py
& 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_module3.py
```
Ожидается: у обоих `FAIL=0`. Оба трогают файлы заявок — если переезд что-то сломал, видно здесь.

- [ ] **Шаг 4: коммит**

```bash
git add backend/app/services/pdf_service.py backend/app/integrations/mail_reader.py
git commit -m "refactor: складывание билетов вынесено в pdf_service — у него теперь два источника"
```

---

### Задача 4: сопоставление брони с заявкой

**Файлы:**
- Создать: `backend/app/services/booking_sync.py`
- Изменить: `backend/test_corteos.py` (блок 3)

**Интерфейсы:**
- Использует: `ParsedReservation`, `fetch_reservation`, `list_changed_reserves` (задачи 1–2);
  `apply_booking_fact` из `app.services.booking_fact`; `attach_ticket_pdfs` (задача 3);
  `plan_email` из `app.services.notify`; `log_action` из `app.services.audit`.
- Даёт следующим задачам:
  ```python
  def apply_reservation(db: Session, parsed: ParsedReservation) -> dict
      # {"matched": bool, "request_id": int | None, "attached": int}
  def poll_and_apply(db: Session) -> dict
      # {"checked": int, "matched": int, "unmatched": int}
  ```

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_corteos.py` перед итоговой строкой:

```python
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

db.query(Request).filter(Request.id == req_id).delete(); db.commit()
```

⚠️ Уборка за собой обязательна: SQLite выдаёт номера удалённых заявок заново, и мусор от
теста прилипает к следующей заявке (эта грабля уже ловилась в `test_visibility`).

- [ ] **Шаг 2: убедиться, что тест падает**

Команда из задачи 1, шаг 3. Ожидается: `ModuleNotFoundError: No module named 'app.services.booking_sync'`.

- [ ] **Шаг 3: написать модуль**

Создать `backend/app/services/booking_sync.py`:

```python
"""Что делать с бронью, пришедшей от Демлинка: найти заявку и применить данные.

Про протокол партнёра не знает — это дело integrations/corteos.py. Здесь только
наши правила: связка по нашему же номеру заявки (OuterId), применение факта через
готовую точку входа booking_fact (она сама пересчитает лимиты и при превышении
остановит заявку до пояснения), складывание билетов и письмо администратору,
если бронь не легла ни на одну заявку.
"""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations import corteos
from app.integrations.corteos import ParsedReservation
from app.models.models import Request, Role, User
from app.services.audit import log_action
from app.services.booking_fact import apply_booking_fact
from app.services.notify import plan_email
from app.services.pdf_service import attach_ticket_pdfs

log = logging.getLogger("portal.corteos")


def _find_request(db: Session, parsed: ParsedReservation) -> Request | None:
    """Заявка ищется ТОЛЬКО по нашему номеру, который мы сами передали при переходе.
    Догадки по ФИО и датам — сознательно не делаем (решение владельца 30.07): лучше
    честное письмо администратору, чем данные, приклеенные не к той командировке."""
    if not parsed.outer_id or not str(parsed.outer_id).isdigit():
        return None
    return db.get(Request, int(parsed.outer_id))


def _tell_admins(db: Session, parsed: ParsedReservation) -> None:
    """Письмо администраторам портала: пришла бронь, а заявки под неё нет."""
    admins = db.scalars(select(User).where(User.role == Role.ADMIN, User.is_active == True)).all()  # noqa: E712
    if not admins:
        log.warning("Бронь %s не сопоставлена, но администраторов в системе нет",
                    parsed.trip_number)
        return
    subject = "Портал: пришла бронь без заявки"
    body = (f"От поставщика пришла бронь № {parsed.trip_number or '—'}, "
            f"но заявки под неё в портале нет.\n"
            f"Номер, который вернул поставщик: {parsed.outer_id or 'не указан'}.\n"
            f"Скорее всего, сотрудник бронировал не через портал.\n"
            f"Данные брони: {parsed.fact}")
    for admin in admins:
        plan_email(db, None, admin.email, subject, body)


def apply_reservation(db: Session, parsed: ParsedReservation) -> dict:
    """Применяет одну бронь к заявке. Возвращает сводку для журнала."""
    req = _find_request(db, parsed)
    if not req:
        _tell_admins(db, parsed)
        db.commit()
        return {"matched": False, "request_id": None, "attached": 0}

    # Их номер командировки храним справочно — по нему человек найдёт заказ у поставщика.
    if parsed.trip_number and not req.external_id:
        req.external_id = parsed.trip_number

    apply_booking_fact(db, req, parsed.fact)

    attached = 0
    if parsed.pdfs:
        try:
            attached = attach_ticket_pdfs(db, req, parsed.pdfs)
        except Exception:
            # билеты — не повод срывать применение факта: данные важнее вложений
            log.exception("Билеты по заявке %s не сохранены", req.id)

    log_action(db, "Данные брони от поставщика",
               f"заказ {parsed.trip_number or '—'}, файлов: {attached}", req.id)
    db.commit()
    return {"matched": True, "request_id": req.id, "attached": attached}


def poll_and_apply(db: Session) -> dict:
    """Фоновая операция: спросить об изменениях и применить всё, что нашлось."""
    summary = {"checked": 0, "matched": 0, "unmatched": 0}
    if not settings.CORTEOS_ENABLED:
        return summary
    for id_reserve in corteos.list_changed_reserves():
        parsed = corteos.fetch_reservation(id_reserve=id_reserve)
        if not parsed:
            continue
        summary["checked"] += 1
        result = apply_reservation(db, parsed)
        summary["matched" if result["matched"] else "unmatched"] += 1
    if summary["checked"]:
        log.info("Опрос поставщика: %s", summary)
    return summary
```

- [ ] **Шаг 4: убедиться, что тест проходит**

Команда из задачи 1, шаг 3. Ожидается: `Итого: OK=19, FAIL=0`.

- [ ] **Шаг 5: коммит**

```bash
git add backend/app/services/booking_sync.py backend/test_corteos.py
git commit -m "feat(Демлинк): бронь ложится на заявку по нашему номеру, иначе письмо администратору"
```

---

### Задача 5: переход к поставщику с предзаполнением

**Файлы:**
- Изменить: `backend/app/integrations/corteos.py` (дописать переход)
- Изменить: `backend/app/api/requests.py` (новый эндпоинт)
- Изменить: `backend/test_corteos.py` (блок 4)
- Изменить: `frontend/src/pages/RequestDetail.tsx`
- Изменить: `frontend/src/pages/RequestNew.tsx`

**Интерфейсы:**
- Даёт: `def build_sso_link(req) -> str | None` — готовая ссылка перехода либо `None`,
  если интеграция выключена или партнёр не ответил.
- Эндпоинт: `POST /api/requests/{id}/provider-link` → `{"url": "https://…"}`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_corteos.py` перед итоговой строкой:

```python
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
```

⚠️ `build_sso_link(None)` должна возвращать `None`, а не падать.

- [ ] **Шаг 2: убедиться, что тест падает**

Команда из задачи 1, шаг 3. Ожидается: `ImportError: cannot import name 'build_sso_link'`.

- [ ] **Шаг 3: дописать переход**

В конец `backend/app/integrations/corteos.py`:

```python
# --- Переход сотрудника к поставщику -----------------------------------------
# Смысл: сотрудник заполняет данные ОДИН РАЗ у нас, к поставщику попадает залогиненным
# и с готовым маршрутом — остаётся выбрать поезд или рейс. Обратной дорогой по тому же
# OuterId к нам приезжает бронь.
#
# Авторизация здесь НЕ логин с паролем, а ключ группы (id_Group + GroupSecurityKey),
# который выдаёт партнёр. Без него стенд отвечает «Security key validation exception».


def build_sso_request(outer_id: str, origin: str, destination: str,
                      date_start: date, date_end: date,
                      employee_name: str, employee_email: str | None) -> str:
    """Собирает запрос на создание перехода. Вынесено отдельно, чтобы проверять
    сборку без обращения к партнёру."""
    parts = (employee_name or "").split()
    last, first, middle = (parts + ["", "", ""])[:3]
    return f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <Set xmlns="https://sso.corteos.ru/">
      <request>
        <OuterId>{outer_id}</OuterId>
        <CurrentRoute>
          <Origin>{origin}</Origin>
          <Destination>{destination}</Destination>
          <DepartureDate>{date_start.isoformat()}T00:00:00</DepartureDate>
          <ReturnDate>{date_end.isoformat()}T00:00:00</ReturnDate>
        </CurrentRoute>
        <Persons>
          <Person>
            <LastName>{last}</LastName>
            <FirstName>{first}</FirstName>
            <MiddleName>{middle}</MiddleName>
          </Person>
        </Persons>
        <AccountDetails id_Group="{settings.CORTEOS_GROUP_ID}"
                        GroupSecurityKey="{settings.CORTEOS_GROUP_KEY}"
                        Email="{employee_email or settings.CORTEOS_LOGIN}"/>
      </request>
    </Set>
  </soap:Body>
</soap:Envelope>"""


def build_sso_link(req) -> str | None:
    """Ссылка, по которой сотрудник попадает к поставщику с готовым маршрутом.
    None — интеграция выключена, нет ключа группы или партнёр не ответил."""
    if req is None or not settings.CORTEOS_ENABLED or not settings.CORTEOS_GROUP_KEY:
        return None
    body = build_sso_request(
        outer_id=str(req.id), origin="Москва", destination=req.destination_city,
        date_start=req.date_start, date_end=req.date_end,
        employee_name=req.employee_name, employee_email=req.employee_email)
    answer = _call(settings.CORTEOS_SSO_URL, "https://sso.corteos.ru/Set", body)
    if not answer:
        return None
    key = _text(ET.fromstring(answer), "CorteosId")
    if not key:
        log.warning("Партнёр не вернул ключ перехода по заявке %s", req.id)
        return None
    # Формат ссылки — из их документации: portalId и необязательный jumpTo
    # (/Rail — ж/д, /Avia — авиабилеты).
    jump = "/Avia" if (req.transport_type or "").lower() == "авиа" else "/Rail"
    return (f"{settings.CORTEOS_PORTAL_URL.rstrip('/')}"
            f"/mods/ssoentrance/go/?portalId={key}&jumpTo={jump}")
```

⚠️ «Москва» как точка отправления зашита сознательно: компания московская, все командировки
считаются от Москвы (то же допущение уже сделано в проверке лимитов и в правиле разбора
билетов). Появятся поездки не из Москвы — здесь и в лимитах менять вместе.

- [ ] **Шаг 4: добавить эндпоинт**

В `backend/app/api/requests.py` рядом с другими действиями по заявке:

Проверка доступа — дословно как в соседнем `get_request` (`app/api/requests.py:282-291`),
своей не изобретать:

```python
@router.post("/{request_id}/provider-link")
def provider_link(request_id: int, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Ссылка перехода к поставщику с предзаполненным маршрутом.
    Права те же, что на просмотр заявки: переходит сам командируемый."""
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    if not can_view(user, req, viewer_department(db, user), request_department(db, req)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Эта заявка вне вашего доступа")

    from app.integrations.corteos import build_sso_link
    url = build_sso_link(req)
    if not url:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Переход к поставщику сейчас недоступен. "
                            "Забронируйте на сайте поставщика обычным способом.")
    return {"url": url}
```

- [ ] **Шаг 5: убедиться, что тесты проходят**

Команда из задачи 1, шаг 3. Ожидается: `Итого: OK=24, FAIL=0`.
Плюс проверка, что права не разъехались:
```powershell
& 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_visibility.py
```
Ожидается: `FAIL=0`.

- [ ] **Шаг 6: кнопка в карточке заявки**

В `frontend/src/pages/RequestDetail.tsx` добавить кнопку рядом с прочими действиями по заявке.
Показывать её командируемому и создателю заявки, пока заявка не закрыта:

```tsx
const [linkLoading, setLinkLoading] = useState(false)

async function openProvider() {
  setLinkLoading(true)
  try {
    const { data } = await api.post(`/api/requests/${id}/provider-link`)
    window.open(data.url, '_blank', 'noopener')
  } catch (e: any) {
    // 503 — интеграция ещё не включена: показываем обычную ссылку поставщика, если она есть
    if (PROVIDER.url) window.open(PROVIDER.url, '_blank', 'noopener')
    else message.info(e?.response?.data?.detail || 'Переход к поставщику недоступен')
  } finally {
    setLinkLoading(false)
  }
}
```

```tsx
<Button onClick={openProvider} loading={linkLoading}>
  Перейти к поставщику ({PROVIDER.name}) ↗
</Button>
```

⚠️ `message` брать ТОЛЬКО через `AntdApp.useApp()` — статический `message` в этом проекте
не получает тему и выглядит размыто (правило из CLAUDE.md).

- [ ] **Шаг 7: убрать кнопку с формы создания**

В `frontend/src/pages/RequestNew.tsx` удалить кнопку перехода и модалку «С возвращением!»,
оставив подсказку в баннере:

```tsx
<Alert type="info" showIcon message="Как бронировать"
  description={`Заполните заявку и сохраните её — затем в карточке нажмите «Перейти к поставщику»:
    маршрут и даты уже будут подставлены. Данные о брони вернутся в заявку сами.`} />
```

Причина переезда: номер, по которому бронь потом опознаётся, — это номер заявки, а до
сохранения его не существует.

- [ ] **Шаг 8: собрать интерфейс**

```powershell
Set-Location C:\TravelmartIntegration\frontend
npm run build
```
Ожидается: сборка без ошибок (`built in …`).

- [ ] **Шаг 9: коммит**

```bash
git add backend/app/integrations/corteos.py backend/app/api/requests.py backend/test_corteos.py frontend/src
git commit -m "feat(Демлинк): переход с предзаполненным маршрутом из карточки заявки"
```

---

### Задача 6: фоновый опрос, уборка заглушки, документация

**Файлы:**
- Изменить: `backend/app/main.py` (после `_start_mail_poller`)
- Удалить: `backend/app/integrations/travelmart.py`
- Изменить: `CLAUDE.md`, `docs/Карта функционала (рабочий список).md`,
  `docs/КОНТЕКСТ — передача агенту.md`

- [ ] **Шаг 1: добавить фоновый опрос**

В `backend/app/main.py` после функции `_start_mail_poller` — по её же образцу:

```python
# --- Фоновое чтение брони у Демлинка (платформа Corteos) ---
# Запускается ТОЛЬКО при CORTEOS_ENABLED=true (после получения доступов от партнёра).
# Опрашиваем изменения сами — приём их сигнала на наш адрес не нужен, а значит не нужны
# ни внешний статический IP, ни HTTPS, ни заявка в IT.
@app.on_event("startup")
def _start_corteos_poller():
    from app.core.config import settings as _s
    if not _s.CORTEOS_ENABLED:
        return
    import threading, time

    def _loop():
        from app.services.booking_sync import poll_and_apply
        while True:
            try:
                with SessionLocal() as db:
                    poll_and_apply(db)
            except Exception:
                log.exception("Сбой чтения брони у поставщика")  # сервер не роняем
            time.sleep(max(60, _s.CORTEOS_POLL_SECONDS))

    threading.Thread(target=_loop, daemon=True, name="corteos-poller").start()
```

- [ ] **Шаг 2: удалить заглушку**

```bash
git rm backend/app/integrations/travelmart.py
```

Проверить, что её никто не звал:
```powershell
Select-String -Path C:\TravelmartIntegration\backend -Pattern "travelmart" -Recurse
```
Ожидается: совпадения только в настройке `MAIL_TRAVELMART_SENDERS` и в комментариях.
Если найдётся живой вызов `on_booking_callback` — остановиться и разобраться, а не удалять.

- [ ] **Шаг 3: прогнать все тесты**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
foreach ($t in @('test_ad_login','test_backup','test_booking_fact','test_corteos','test_finalize','test_module3','test_module5','test_module15','test_ticketing','test_v40','test_validation','test_visibility')) {
  Write-Host "== $t"; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' "$t.py" | Select-String "Итого|FAIL"
}
```
Ожидается: у всех двенадцати `FAIL=0`.

- [ ] **Шаг 4: обновить документацию**

В `CLAUDE.md` — точечной правкой (файл не пересоздавать!) добавить в конец раздела о Демлинке:

```markdown
### ✅ Интеграция с Демлинк — код готов, ждёт доступов (2026-07-30)
Портал передаёт свой № заявки при переходе (`OuterId`) и по нему же узнаёт бронь: даты,
город, класс, стоимость, PDF-билеты. Лимиты пересчитываются по факту через готовую точку
входа `booking_fact`. Не сопоставилось — письмо администратору, процесс не ломается.
Файлы: `integrations/corteos.py` (протокол), `services/booking_sync.py` (правила),
`test_corteos.py` (на записанных образцах), `check_corteos.py` (проверка связи).
⏳ Для включения нужны от партнёра ДВЕ вещи: учётка на чтение (`CORTEOS_LOGIN`/`PASSWORD`)
и ключ группы для перехода (`CORTEOS_GROUP_ID`/`GROUP_KEY`) + адрес кабинета
(`CORTEOS_PORTAL_URL`). Затем `CORTEOS_ENABLED=true` и перезапуск.
Методов поиска и бронирования у партнёра НЕТ — переход сотрудника на их сайт остаётся
при любом объёме интеграции (проверено по контракту 30.07, `docs/corteos_wsdl/`).
```

В `docs/Карта функционала (рабочий список).md` перевести строки про API Демлинка из
«не начато» в «код готов, ждёт доступов».

В `docs/КОНТЕКСТ — передача агенту.md` заменить абзац «Проект 2 — НЕ НАЧАТ, ждёт доступа»
на описание сделанного и список того, что просим у партнёра.

- [ ] **Шаг 5: коммит**

```bash
git add backend/app/main.py backend/app/integrations/travelmart.py CLAUDE.md docs
git commit -m "feat(Демлинк): фоновое чтение брони, заглушка-ловушка удалена, документация обновлена"
```

---

## После выполнения — что сказать владельцу

Работает всё, кроме живой проверки: она невозможна до получения доступов. Письмо партнёру
должно просить ровно четыре вещи:

1. **Email и пароль** учётной записи к демо-среде — чтение брони;
2. **`id_Group` и `GroupSecurityKey`** — переход с предзаполнением;
3. **адрес личного кабинета** (домен) — из него собирается ссылка перехода;
4. подтверждение, что доступ к демо-среде бесплатен.

В день получения: вписать в `backend/.env`, запустить `check_corteos.py` (должен показать
полученный токен), затем `CORTEOS_ENABLED=true` и перезапуск портала.
