"""Автопроверка лимитов командировки (ТЗ v4.0, таблица «Лимиты.png»).

Категории и нормы (подтверждено пользователем 2026-07-15):
  • gendir           — всё «по факту», НЕ проверяется;
  • management_head  — авиа эконом; ж/д купе/СВ; проживание МСК 10 000 / регионы 8 000;
                       спецправило ж/д МСК↔СПб: ≤ 13 200;
  • lead_manager     — то же по классу/проживанию, но ж/д МСК↔СПб: ≤ 11 000;
  • staff            — авиа эконом; ж/д купе/плацкарт; проживание МСК 7 600 / регионы 6 100.

Суточные у всех 700 ₽ (не проверяются — фиксированы).
Проживание считается ПО МЕСТУ НАЗНАЧЕНИЯ: в Москву → лимит «МСК»; из Москвы в регион → «Регионы».
На старте — только РФ (загран отложен).
"""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import Employee, LimitRule, Setting, PER_DIEM_KEY

log = logging.getLogger("portal.limits")


def _class_line(item: str, raw: str, rank_table: dict, ceiling: str) -> dict:
    """Строка проверки класса. Незнакомое слово — НЕ превышение, а вопрос человеку:
    источники пишут по-своему («Плацкартный», «Economy»), и молчаливое «превышение»
    останавливало бы законную дешёвую бронь. Само значение обязательно видно в строке
    и в журнале — иначе разбираться не с чем."""
    value = (raw or "").strip().lower()
    if value not in rank_table:
        log.warning("Неизвестный класс билета %r — проверка отдана человеку", raw)
        return {"item": item, "value": raw, "limit": f"не выше «{ceiling}»", "status": "unknown",
                "note": f"Класс «{raw}» портал не знает — проверьте вручную."}
    ok = rank_table[value] <= rank_table[ceiling]
    return {"item": item, "value": raw, "limit": f"не выше «{ceiling}»",
            "status": "ok" if ok else "exceeded",
            "note": "" if ok else "Класс выше разрешённого."}

# Классы транспорта по «уровню комфорта» (проверяем, что не выше разрешённого потолка).
AIR_RANK = {"эконом": 1, "комфорт": 2, "бизнес": 3}
RAIL_RANK = {"плацкарт": 1, "сидячий": 1, "купе": 2, "св": 3, "люкс": 3}

# Нормы «как было в коде» — ими таблица заполняется при первом старте (services/seed.py)
# и они же служат запасом, если значение в базе испорчено. Генерального директора здесь
# нет: его командировки не проверяются.
DEFAULT_RULES = {
    Employee.CAT_MANAGEMENT: {
        "air_max": "эконом", "rail_max": "св",
        "hotel_msk": 10000, "hotel_region": 8000, "spb_rail": 13200,
        "taxi_classes": "econom,comfort,comfortplus",
    },
    Employee.CAT_LEAD: {
        "air_max": "эконом", "rail_max": "св",
        "hotel_msk": 10000, "hotel_region": 8000, "spb_rail": 11000,
        "taxi_classes": "econom,comfort",
    },
    Employee.CAT_STAFF: {
        "air_max": "эконом", "rail_max": "купе",
        "hotel_msk": 7600, "hotel_region": 6100, "spb_rail": None,
        "taxi_classes": "econom",
    },
}
DEFAULT_PER_DIEM = 700   # суточные по РФ; заграница (2500 ₽) отложена — нет образца билета


def load_rules(db: Session) -> dict[str, dict]:
    """Нормы из базы в том виде, в каком их ждёт check_limits."""
    rows = db.scalars(select(LimitRule)).all()
    return {r.category: {"air_max": r.air_max, "rail_max": r.rail_max,
                         "hotel": {"msk": r.hotel_msk, "region": r.hotel_region},
                         "spb_rail": r.spb_rail, "taxi_classes": r.taxi_classes}
            for r in rows}


def taxi_classes_for(db: Session, category: str) -> list[str]:
    """Какие классы машин корпоративного такси разрешены сотруднику этой категории.

    Пустой список = ограничения нет (генеральный директор). Если строки норм в базе нет —
    отдаём САМЫЙ СТРОГИЙ класс, а не «без ограничения»: ошибка в справочнике не должна
    открывать бизнес-класс. Это то же правило, что и у проверки лимитов, где пропавшая
    строка даёт «проверьте вручную», а не «проверка не нужна».
    """
    if category == Employee.CAT_GENDIR:
        return []
    row = db.get(LimitRule, category)
    if row is None:
        log.warning("Нет норм для категории %r — класс такси взят самый строгий", category)
        return ["econom"]
    return [c.strip() for c in (row.taxi_classes or "").split(",") if c.strip()]


def per_diem(db: Session) -> int:
    """Суточные по РФ. Значение хранится строкой — если оно испорчено, берём запас
    из кода: сорванная генерация «Титула» хуже, чем устаревшая цифра в нём."""
    row = db.get(Setting, PER_DIEM_KEY)
    try:
        return int(row.value) if row else DEFAULT_PER_DIEM
    except (TypeError, ValueError):
        log.warning("Суточные в базе испорчены (%r) — взят запас %s", row.value, DEFAULT_PER_DIEM)
        return DEFAULT_PER_DIEM

MOSCOW_NAMES = {"москва", "moscow", "г. москва", "г москва"}
SPB_NAMES = {"санкт-петербург", "спб", "санкт петербург", "petersburg", "saint petersburg", "с-пб"}


def _norm_city(name: str) -> str:
    return (name or "").strip().lower().replace("ё", "е")


def is_moscow(city: str) -> bool:
    return _norm_city(city) in MOSCOW_NAMES


def is_spb(city: str) -> bool:
    return _norm_city(city) in SPB_NAMES


def check_limits(db: Session, *, category: str, destination_city: str,
                 origin_city: str = "Москва",
                 transport_type: str | None = None,
                 transport_class: str | None = None,
                 transport_cost: float | None = None,
                 accommodation_cost: float | None = None) -> dict:
    """Возвращает результат проверки:
        {
          "overall": "within" | "exceeded" | "insufficient" | "not_checked",
          "category": <код>, "category_title": <текст>,
          "lines": [ {item, value, limit, status, note} ],  # status: ok|exceeded|unknown
        }
    """
    result = {
        "category": category,
        "category_title": Employee.CATEGORY_TITLES.get(category, category),
        "lines": [],
    }

    if category == Employee.CAT_GENDIR:   # ген. директор — не проверяется
        result["overall"] = "not_checked"
        result["lines"].append({
            "item": "Проверка лимитов", "value": "—", "limit": "по факту",
            "status": "ok", "note": "Командировки генерального директора не проверяются."})
        return result

    norms = load_rules(db).get(category)
    if norms is None:
        # Пропавшая строка норм — это НЕ «лимитов нет». Раньше и директор, и незнакомая
        # категория давали один ответ «не проверяется», то есть опечатка молча снимала
        # проверку. Теперь отдаём проверку человеку.
        log.warning("В справочнике нет норм для категории %r — проверка отдана человеку", category)
        result["overall"] = "insufficient"
        result["lines"].append({
            "item": "Проверка лимитов", "value": "—", "limit": "—", "status": "unknown",
            "note": f"В справочнике нет норм для категории «{result['category_title']}» — "
                    "проверьте вручную и сообщите администратору портала."})
        return result

    dest_msk = is_moscow(destination_city)
    lines = result["lines"]
    statuses = []

    # --- 1. Класс транспорта ---
    ttype = (transport_type or "").lower()
    tclass = (transport_class or "").strip().lower()
    if "авиа" in ttype:
        if not tclass:
            lines.append({"item": "Класс авиабилета", "value": "не указан",
                          "limit": norms["air_max"], "status": "unknown",
                          "note": "Класс не указан — проверьте вручную."})
            statuses.append("unknown")
        else:
            line = _class_line("Класс авиабилета", transport_class, AIR_RANK, norms["air_max"])
            lines.append(line)
            statuses.append(line["status"])
    elif "ж/д" in ttype or "жд" in ttype or "поезд" in ttype:
        if not tclass:
            lines.append({"item": "Класс ж/д билета", "value": "не указан",
                          "limit": f"не выше «{norms['rail_max']}»", "status": "unknown",
                          "note": "Класс не указан — проверьте вручную."})
            statuses.append("unknown")
        else:
            line = _class_line("Класс ж/д билета", transport_class, RAIL_RANK, norms["rail_max"])
            lines.append(line)
            statuses.append(line["status"])

        # Спецправило ж/д МСК↔СПб (сумма билетов)
        route_msk_spb = ((is_moscow(origin_city) and is_spb(destination_city))
                         or (is_spb(origin_city) and is_moscow(destination_city)))
        if route_msk_spb and norms["spb_rail"]:
            if transport_cost is None:
                lines.append({"item": "Стоимость ж/д МСК↔СПб", "value": "не указана",
                              "limit": f"≤ {norms['spb_rail']:,.0f} ₽".replace(",", " "),
                              "status": "unknown", "note": "Стоимость не указана — проверьте вручную."})
                statuses.append("unknown")
            else:
                ok = transport_cost <= norms["spb_rail"]
                lines.append({"item": "Стоимость ж/д МСК↔СПб",
                              "value": f"{transport_cost:,.0f} ₽".replace(",", " "),
                              "limit": f"≤ {norms['spb_rail']:,.0f} ₽".replace(",", " "),
                              "status": "ok" if ok else "exceeded",
                              "note": "" if ok else "Стоимость выше лимита для маршрута МСК↔СПб."})
                statuses.append("ok" if ok else "exceeded")

    # --- 2. Проживание (по месту назначения) ---
    if accommodation_cost is not None:
        hotel_limit = norms["hotel"]["msk"] if dest_msk else norms["hotel"]["region"]
        where = "Москва" if dest_msk else "регион"
        ok = accommodation_cost <= hotel_limit
        lines.append({"item": f"Проживание (место назначения: {where})",
                      "value": f"{accommodation_cost:,.0f} ₽/сутки".replace(",", " "),
                      "limit": f"≤ {hotel_limit:,.0f} ₽/сутки".replace(",", " "),
                      "status": "ok" if ok else "exceeded",
                      "note": "" if ok else "Стоимость проживания выше лимита."})
        statuses.append("ok" if ok else "exceeded")

    # --- 3. Суточные (справочно; норма из справочника, одна на всех) ---
    allowance = per_diem(db)
    lines.append({"item": "Суточные", "value": f"{allowance} ₽", "limit": f"{allowance} ₽",
                  "status": "ok", "note": "Фиксированная норма (РФ)."})

    if "exceeded" in statuses:
        result["overall"] = "exceeded"
    elif "unknown" in statuses or not statuses:
        result["overall"] = "insufficient"
    else:
        result["overall"] = "within"
    return result


OVERALL_TITLES = {
    "within": "В пределах лимитов",
    "exceeded": "Есть превышение лимитов",
    "insufficient": "Недостаточно данных — проверьте вручную",
    "not_checked": "Не проверяется",
}


def can_edit_limits(db: Session, user) -> bool:
    """Кто вправе менять нормы: генеральный директор, администратор портала и те,
    кого владелец назвал в настройке LIMITS_EDITORS (сегодня — административный отдел).

    Сессия базы нужна потому, что список правщиков переехал на экран
    «Администрирование → Настройки» и живёт в базе поверх .env.

    Проверка живёт на сервере. Признак, который эндпоинт отдаёт браузеру, — удобство,
    чтобы не рисовать активные поля зря, а не защита.
    """
    from app.core.config import split_list
    from app.models.models import Role
    from app.services import appsettings

    if user is None:
        return False
    if user.role in (Role.DIRECTOR, Role.ADMIN):
        return True
    allowed = {e.lower() for e in split_list(appsettings.get_str(db, "LIMITS_EDITORS"))}
    return (user.email or "").strip().lower() in allowed
