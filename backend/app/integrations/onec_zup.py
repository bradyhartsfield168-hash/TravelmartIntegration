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


# Как организации называются в 1С (поиск там идёт по подстроке наименования):
# «МФО» в 1С так и называется (ООО «МФО»), а вот «МФД» — только полным именем.
ORG_1C_NAMES = {
    "МФД": "Медико-фармацевтический дистрибьютор",
    "МФО": "МФО",
}


def _payload(req, employee) -> dict:
    """Собирает JSON для 1С из заявки и справочника сотрудников."""
    org = (getattr(employee, "organization", None)
           or (req.payer if req.payer in ("МФД", "МФО") else None) or "")
    org = ORG_1C_NAMES.get(org, org)
    tab = getattr(employee, "tab_number", None) or ""
    country = (req.destination_country or "").strip()
    city = (req.destination_city or "").strip()
    location = f"{country}, г. {city}" if country else (f"г. {city}" if city else "")
    return {
        "tabNumber": tab,
        "employeeName": req.employee_name,
        "organization": org,
        "payer": ORG_1C_NAMES.get(req.payer, req.payer) or org,
        "dateStart": req.date_start.isoformat(),
        "dateEnd": req.date_end.isoformat(),
        "location": location,
        "purpose": (req.purpose or "").strip(),
        "approvedBy": settings.ONEC_APPROVER,  # «Расчет утвердил» в документе 1С
        # ПОБЕДНАЯ формула расчёта (найдена 2026-07-19, №0000-000038 рассчитан!):
        # 1) заполняем «Вид расчёта» = «Командировка» (форма 1С делает это сама при
        #    создании, а при программном создании поле пустое — из-за этого расчёт падал);
        # 2) берём структуру параметров расчёта (конструктор или руками);
        # 3) заполняем «Дату начала командировки» (дату события для среднего заработка);
        # 4) вызываем типовой расчёт Док.Рассчитать(ПР) — 1С сама считает средний
        #    заработок, НДФЛ и создаёт строку в «Начислено (подробно)»;
        # 5) Расчёт документа. ВИЗУ здесь НЕ ставим — её проставляет модуль 1С ПОСЛЕ
        #    проведения (см. approvedBy ниже). Причина (зонд 2026-07-20): типовое
        #    проведение с включённой галочкой «Расчет утвердил» перебивает поле
        #    «Рассчитал» на текущего пользователя сеанса (напр. «Власенко Юлия»).
        #    Поэтому проводим без визы, а визу дописываем плоской записью в модуле.
        "calcCall": (
            'Если НЕ ЗначениеЗаполнено(Док.ВидРасчета) Тогда '
            'Попытка Док.ВидРасчета = ПланыВидовРасчета.Начисления.НайтиПоНаименованию("Командировка"); Исключение КонецПопытки; '
            'КонецЕсли; '
            'ПР = Неопределено; Попытка ПР = РасчетДокументовБЗККлиентСервер.ПараметрыРасчета(); Исключение КонецПопытки; '
            'Если ПР = Неопределено Тогда ПР = Новый Структура("ПерезаполнитьНачисления,ОбновитьРасчетДенежногоСодержания,СохранятьИсправления,СкорректированСреднийЗаработок,ОбновитьДанныеДляРасчетаСреднего", Истина, Ложь, Ложь, Ложь, Истина); КонецЕсли; '
            'Док.ДатаНачалаСобытия = Док.ДатаНачала; '
            'Док.Рассчитать(ПР);'
        ),
        "requestId": req.id,
    }


def _post(payload: dict) -> dict:
    """Общий POST в наш HTTP-сервис 1С. Возвращает разобранный JSON-ответ."""
    url = settings.ONEC_BASE_URL.rstrip("/") + settings.ONEC_TRIPS_PATH
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/json; charset=utf-8")
    token = base64.b64encode(
        f"{settings.ONEC_USER}:{settings.ONEC_PASSWORD}".encode("utf-8")).decode("ascii")
    request.add_header("Authorization", "Basic " + token)
    resp = urllib.request.urlopen(request, timeout=settings.ONEC_TIMEOUT)
    return json.loads(resp.read().decode("utf-8"))


def create_trip_in_1c(req, employee=None) -> dict:
    """Создаёт командировку в 1С:ЗУП. Возвращает {ok, status, number?, error?}.

    Никогда не выбрасывает исключение — при любой проблеме возвращает ok=False со
    статусом для журнала, чтобы не сорвать закрытие заявки.
    """
    if not settings.ONEC_ENABLED:
        return {"ok": False, "skipped": True,
                "status": "1С не подключена (ONEC_ENABLED=false) — документ в 1С не создавался."}

    try:
        data = _post(_payload(req, employee))
        if data.get("ok"):
            calc = "" if data.get("calculated") else " ⚠️ Документ НЕ рассчитан — рассчитать в 1С вручную."
            visa = "" if data.get("visa") else " ⚠️ Виза «Расчет утвердил» не проставлена."
            return {"ok": True, "number": data.get("number"), "ref": data.get("ref"),
                    "calculated": data.get("calculated"), "visa": data.get("visa"),
                    "status": f"Командировка создана в 1С:ЗУП №{data.get('number')} "
                              f"от {data.get('date', '')}.{calc}{visa}"}
        return {"ok": False, "error": data.get("error"),
                "status": f"1С отклонила создание командировки: {data.get('error')}"}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        return {"ok": False, "error": detail,
                "status": f"Ошибка 1С при создании командировки (HTTP {exc.code}): {detail}"}
    except Exception as exc:  # сеть, таймаут, неверный ответ
        return {"ok": False, "error": str(exc),
                "status": f"Нет связи с 1С: {exc.__class__.__name__}"}


def delete_trip_in_1c(number: str) -> dict:
    """Помечает на удаление документ «Командировка» в 1С по его номеру.

    Используется для уборки тестовых документов; в боевом потоке не вызывается.
    """
    if not settings.ONEC_ENABLED:
        return {"ok": False, "skipped": True, "status": "1С не подключена (ONEC_ENABLED=false)."}
    try:
        data = _post({"op": "delete", "number": number})
        if data.get("ok"):
            return {"ok": True, "deleted": data.get("deleted", 0),
                    "status": f"Командировка №{number} помечена на удаление в 1С "
                              f"(документов: {data.get('deleted', 0)})."}
        return {"ok": False, "error": data.get("error"),
                "status": f"1С не удалила командировку №{number}: {data.get('error')}"}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        return {"ok": False, "error": detail,
                "status": f"Ошибка 1С при удалении (HTTP {exc.code}): {detail}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc),
                "status": f"Нет связи с 1С: {exc.__class__.__name__}"}
