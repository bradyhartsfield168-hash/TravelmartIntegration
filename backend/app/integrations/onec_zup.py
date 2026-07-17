"""Клиент интеграции с 1С:ЗУП — создание документа «Командировка» по HTTP-сервису.

Вызывает наш HTTP-сервис в 1С (POST /hs/trips на опубликованной базе), передавая
данные командировки JSON-ом. Состав данных — по памятке HR (форма «Командировка»):
организация, сотрудник (по табельному номеру), даты, страна/город, за счёт средств, цель.

Пока ONEC_ENABLED=false — реального вызова НЕТ (заглушка): функция сообщает, что 1С
не подключена, и заявка спокойно идёт дальше. Когда расширение загружено в базу и в
.env заданы ONEC_ENABLED=true + ONEC_PASSWORD — начинает реально создавать документы.

Сбой связи/ошибка 1С НЕ роняет процесс — возвращаем результат со статусом, который
портал пишет в журнал заявки (как и с письмами).
"""
import base64
import json
import urllib.error
import urllib.request

from app.core.config import settings


def _payload(req, employee) -> dict:
    """Собирает JSON для 1С из заявки и справочника сотрудников."""
    org = (getattr(employee, "organization", None)
           or (req.payer if req.payer in ("МФД", "МФО") else None) or "")
    tab = getattr(employee, "tab_number", None) or ""
    country = (req.destination_country or "").strip()
    city = (req.destination_city or "").strip()
    location = f"{country}, г. {city}" if country else (f"г. {city}" if city else "")
    return {
        "tabNumber": tab,
        "employeeName": req.employee_name,
        "organization": org,
        "payer": req.payer or org,
        "dateStart": req.date_start.isoformat(),
        "dateEnd": req.date_end.isoformat(),
        "location": location,
        "purpose": (req.purpose or "").strip(),
        "requestId": req.id,
    }


def create_trip_in_1c(req, employee=None) -> dict:
    """Создаёт командировку в 1С:ЗУП. Возвращает {ok, status, number?, error?}.

    Никогда не выбрасывает исключение — при любой проблеме возвращает ok=False со
    статусом для журнала, чтобы не сорвать закрытие заявки.
    """
    if not settings.ONEC_ENABLED:
        return {"ok": False, "skipped": True,
                "status": "1С не подключена (ONEC_ENABLED=false) — документ в 1С не создавался."}

    url = settings.ONEC_BASE_URL.rstrip("/") + settings.ONEC_TRIPS_PATH
    body = json.dumps(_payload(req, employee), ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/json; charset=utf-8")
    token = base64.b64encode(
        f"{settings.ONEC_USER}:{settings.ONEC_PASSWORD}".encode("utf-8")).decode("ascii")
    request.add_header("Authorization", "Basic " + token)

    try:
        resp = urllib.request.urlopen(request, timeout=settings.ONEC_TIMEOUT)
        data = json.loads(resp.read().decode("utf-8"))
        if data.get("ok"):
            return {"ok": True, "number": data.get("number"), "ref": data.get("ref"),
                    "status": f"Командировка создана в 1С:ЗУП №{data.get('number')} "
                              f"от {data.get('date', '')}."}
        return {"ok": False, "error": data.get("error"),
                "status": f"1С отклонила создание командировки: {data.get('error')}"}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        return {"ok": False, "error": detail,
                "status": f"Ошибка 1С при создании командировки (HTTP {exc.code}): {detail}"}
    except Exception as exc:  # сеть, таймаут, неверный ответ
        return {"ok": False, "error": str(exc),
                "status": f"Нет связи с 1С: {exc.__class__.__name__}"}
