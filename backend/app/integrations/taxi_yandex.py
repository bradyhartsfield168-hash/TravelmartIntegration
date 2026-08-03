"""Общение с API Яндекс Такси Бизнес — ЕДИНСТВЕННАЯ точка выхода в их сеть.

Портал не заказывает машину и не тратит деньги. Он умеет ровно три вещи: завести
сотрудника в кабинете, выдать ему лимит (какие классы машин и на какие даты) и прочитать
совершённые поездки. Заказ сотрудник делает в приложении Яндекс Go.

Документация: https://taxi__business-api.docs-viewer.yandex.ru/ru/ (прочитана 03.08.2026).
Живьём НЕ проверено — ключа ещё нет; первый запуск наверняка потребует правок разбора.
"""
import json
import logging
import re
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import date, datetime

from app.core.config import settings

log = logging.getLogger("portal.taxi")


class TaxiError(Exception):
    """Ошибка при общении с Яндексом. Текст пишется для человека: он попадёт в карточку
    заявки, а не только в технический журнал."""


class TaxiConflict(TaxiError):
    """Телефон уже занят — партнёр вернул идентификатор существующего сотрудника.
    Это штатный путь, а не сбой: такого сотрудника мы просто используем."""

    def __init__(self, detail: dict):
        self.existing_user_id = (detail.get("extra") or {}).get("conflict_user_id")
        super().__init__(detail.get("message") or "Такой телефон в кабинете уже есть.")


# Классы машин, которые портал знает. Свободный ввод не принимаем: неизвестное слово
# Яндекс отвергнет уже в момент создания лимита, и человек увидит невнятную ошибку.
TAXI_CLASSES = {
    "econom": "эконом",
    "comfort": "комфорт",
    "comfortplus": "комфорт+",
    "business": "бизнес",
    "minivan": "минивэн",
}


# Юр. лица, у которых есть кабинет корпоративного такси. Всё остальное (GreenEmpire,
# пустое значение, незнакомая строка) — такси недоступно.
TAXI_ORGS = ("МФД", "МФО")

_TOKEN_SETTINGS = {
    "МФД": ("TAXI_TOKEN_MFD", "TAXI_CLIENT_ID_MFD"),
    "МФО": ("TAXI_TOKEN_MFO", "TAXI_CLIENT_ID_MFO"),
}


def token_for(org: str | None) -> tuple[str, str] | None:
    """Ключ и идентификатор кабинета для юр. лица; None — такси ему недоступно.

    Одна функция на весь портал: и правило «у кого есть кабинет», и выбор ключа. Иначе
    список юр. лиц с такси разъедется по коду, и однажды заказ уйдёт не в тот кабинет.
    Незаполненный ключ = кабинет ещё не подключили — это не ошибка, а «пока нельзя».
    """
    names = _TOKEN_SETTINGS.get((org or "").strip())
    if names is None:
        return None
    token = getattr(settings, names[0], "") or ""
    if not token:
        return None
    return token, (getattr(settings, names[1], "") or "")


@dataclass
class TaxiRide:
    """Одна поездка из ответа партнёра."""
    order_id: str
    user_id: str
    started_at: datetime | None
    finished_at: datetime | None
    source: str
    destination: str
    tariff: str
    status: str
    cost: float | None       # None, пока поездка не завершена — цена приходит по окончании


_PHONE_DIGITS = re.compile(r"\D+")


def normalize_phone(raw: str | None) -> str | None:
    """«8 (911) 034-34-81» и «+7 911 034 34 81» → «+79110343481».

    Приведение живёт в ОДНОМ месте намеренно: если один и тот же номер попадёт к Яндексу
    в двух видах, один и тот же человек заведётся в кабинете дважды — со вторым лимитом,
    о котором никто не знает.
    """
    digits = _PHONE_DIGITS.sub("", raw or "")
    if len(digits) == 11 and digits[0] in ("7", "8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    else:
        return None
    return "+" + digits


def _call(method: str, path: str, org: str | None, *, body: dict | None = None,
          params: str = "", idempotency: bool = False) -> dict:
    """Запрос к кабинету нужного юр. лица. В отличие от Демлинка ошибку НЕ глотаем:
    причину должен увидеть человек в карточке заявки («не указан телефон», «номер занят»),
    иначе он останется с молчаливой красной плашкой."""
    if not settings.TAXI_ENABLED:
        raise TaxiError("Корпоративное такси выключено в настройках портала.")
    keys = token_for(org)
    if keys is None:
        raise TaxiError(f"У юр. лица «{org or 'не выбрано'}» нет кабинета корпоративного такси.")
    token, client_id = keys

    url = f"{settings.TAXI_BASE_URL}{path}{params}"
    headers = {"Authorization": f"Bearer {token}",
               "Content-Type": "application/json"}
    if client_id:
        headers["X-YaTaxi-Selected-Corp-Client-Id"] = client_id
    if idempotency:
        # Повторно отправленный запрос не должен создавать вторую сущность — партнёр
        # различает их по этому заголовку.
        headers["X-Idempotency-Token"] = str(uuid.uuid4())

    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=settings.TAXI_TIMEOUT) as answer:
            raw = answer.read().decode("utf-8")
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8"))
        except Exception:  # noqa: BLE001 — тело ошибки может быть не JSON, это не повод падать
            detail = {}
        if exc.code == 400 and isinstance(detail, dict):
            # Занятый телефон — штатный путь, а не сбой: партнёр возвращает существующего
            # сотрудника. Пробрасываем как есть, решение принимает вызывающий.
            raise TaxiConflict(detail) from exc
        # В текст ошибки НЕ кладём url и заголовки: там ключ доступа.
        raise TaxiError(f"Яндекс Такси ответил ошибкой {exc.code}: "
                        f"{(detail or {}).get('message') or 'подробностей нет'}") from exc
    except TaxiError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise TaxiError(f"Не удалось связаться с Яндекс Такси: {exc}") from exc


def find_user_by_phone(phone: str, org: str) -> str | None:
    """Идентификатор сотрудника в кабинете юр. лица; None — если его там нет."""
    if not settings.TAXI_ENABLED:
        return None
    try:
        answer = _call("POST", "/users/by_phone", org, body={"phone": phone})
    except TaxiError:
        return None      # нет так нет: вызывающий заведёт сотрудника
    return answer.get("id")


def list_users(org: str) -> list[dict]:
    """Весь список сотрудников кабинета (постранично). Нужен служебному check_taxi.py."""
    if not settings.TAXI_ENABLED:
        return []
    users, cursor = [], None
    while True:
        params = f"?limit=100{'&cursor=' + cursor if cursor else ''}"
        answer = _call("GET", "/users", org, params=params)
        users.extend(answer.get("items") or [])
        cursor = answer.get("cursor")
        if not cursor:
            return users


def create_limit(title: str, classes: list[str], start: date, end: date, org: str) -> str:
    """Лимит на одну командировку: какие классы машин и на какие даты."""
    body = {
        "title": title,
        "service": "taxi",
        "categories": classes,
        "time_restrictions": [{
            "type": "range_date",
            "start_date": f"{start.isoformat()}T00:00:00",
            "end_date": f"{end.isoformat()}T23:59:59",
        }],
    }
    answer = _call("POST", "/limit", org, body=body, idempotency=True)
    limit_id = answer.get("id")
    if not limit_id:
        raise TaxiError("Яндекс Такси не вернул идентификатор лимита.")
    return limit_id


def create_user(fullname: str, phone: str, email: str | None, limit_id: str, org: str) -> str:
    """Завести сотрудника в кабинете. Телефон занят → отдаём существующего."""
    body = {"fullname": fullname, "phone": phone, "is_active": True,
            "limits": [{"limit_id": limit_id, "service": "taxi"}]}
    if email:
        body["email"] = email
    try:
        answer = _call("POST", "/users", org, body=body, idempotency=True)
    except TaxiConflict as exc:
        if exc.existing_user_id:
            return exc.existing_user_id
        raise
    user_id = answer.get("id")
    if not user_id:
        raise TaxiError("Яндекс Такси не вернул идентификатор сотрудника.")
    return user_id


def attach_limit(user_id: str, limit_id: str, org: str) -> None:
    """Привязать лимит к уже существующему сотруднику."""
    _call("PATCH", "/users", org, params=f"?user_id={user_id}",
          body={"is_active": True, "limits": [{"limit_id": limit_id, "service": "taxi"}]})


def parse_rides(answer: dict) -> list[TaxiRide]:
    """Ответ со списком поездок → наши записи. Разбор не падает на пропущенном поле:
    состав ответа партнёра вживую не проверен, и одна незнакомая поездка не должна
    ронять весь опрос."""
    def when(value):
        try:
            return datetime.fromisoformat(value) if value else None
        except ValueError:
            return None

    rides = []
    for item in (answer.get("orders") or []):
        try:
            rides.append(TaxiRide(
                order_id=str(item.get("id") or ""),
                user_id=str(item.get("user_id") or ""),
                started_at=when(item.get("due_date")),
                finished_at=when(item.get("finished_date")),
                source=((item.get("source") or {}).get("fullname") or ""),
                destination=((item.get("destination") or {}).get("fullname") or ""),
                tariff=str(item.get("class") or ""),
                status=str(item.get("status") or ""),
                cost=float(item["cost"]) if item.get("cost") is not None else None,
            ))
        except Exception as exc:  # noqa: BLE001
            log.warning("Поездка не разобрана, пропущена: %s", exc)
    return rides


def list_rides(since: datetime | None, till: datetime | None, org: str) -> list[TaxiRide]:
    """Поездки кабинета юр. лица за период. Партнёр не умеет фильтровать по сотруднику —
    раскладываем по заявкам на своей стороне (см. services/taxi_rides.py)."""
    if not settings.TAXI_ENABLED or token_for(org) is None:
        return []
    params = "?limit=100"
    if since:
        params += f"&since_datetime={since.isoformat()}"
    if till:
        params += f"&till_datetime={till.isoformat()}"
    return parse_rides(_call("GET", "/orders/list", org, params=params))
