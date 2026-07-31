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

# Несопоставленные брони: не дублируем письмо администратору на каждый опрос одной
# и той же брони (партнёр может годами присылать её в списке изменений).
# ponytail: только в памяти процесса — переживёт минуты между опросами планировщика,
# но не перезапуск сервера. Апгрейд — если после перезапуска реально пойдёт поток
# дублей, перенести отметку в БД (например, в саму заявку/отдельную таблицу).
_unmatched_notified: set[tuple[str | None, str | None]] = set()


def _find_request(db: Session, parsed: ParsedReservation) -> Request | None:
    """Заявка ищется ТОЛЬКО по нашему номеру, который мы сами передали при переходе.
    Догадки по ФИО и датам — сознательно не делаем (решение владельца 30.07): лучше
    честное письмо администратору, чем данные, приклеенные не к той командировке."""
    if not parsed.outer_id or not str(parsed.outer_id).isdigit():
        return None
    return db.get(Request, int(parsed.outer_id))


def _tell_admins(db: Session, parsed: ParsedReservation) -> None:
    """Письмо администраторам портала: пришла бронь, а заявки под неё нет."""
    key = (parsed.outer_id, parsed.trip_number)
    # Без обоих номеров дедуп невозможен — разные брони без номеров не отличить друг
    # от друга по ключу (None, None), и первое письмо молча проглотило бы все
    # следующие. В таком случае просто не дедупим — шлём каждый раз.
    dedupe = bool(parsed.outer_id or parsed.trip_number)
    if dedupe:
        if key in _unmatched_notified:
            log.info("Бронь %s уже отмечена как несопоставленная — повторно не сообщаем",
                      parsed.trip_number)
            return
        _unmatched_notified.add(key)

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
    """Применяет одну бронь к заявке. Возвращает сводку для журнала.

    Решение — принимать ли факт — целиком за `apply_booking_fact` (закрытая заявка,
    неизменившийся повтор). Если она отказала, дальше ничего не трогаем: ни билеты,
    ни номер командировки, ни запись «применено» в журнал — иначе поздняя или
    повторная бронь тихо подменяла бы уже ушедшие в «Титул» и в 1С данные закрытой
    заявки. Честная запись о том, что бронь приходила, уже сделана внутри
    `apply_booking_fact` — здесь её дублировать не нужно.
    """
    req = _find_request(db, parsed)
    if not req:
        _tell_admins(db, parsed)
        db.commit()
        return {"matched": False, "request_id": None, "attached": 0}

    fact_result = apply_booking_fact(db, req, parsed.fact)
    if not fact_result["applied"]:
        db.commit()
        return {"matched": True, "request_id": req.id, "attached": 0,
                "applied": False, "reason": fact_result["reason"]}

    # Их номер командировки храним справочно — по нему человек найдёт заказ у поставщика.
    # Перезаписываем ТОЛЬКО после успешного применения факта — не раньше.
    if parsed.trip_number and not req.external_id:
        req.external_id = parsed.trip_number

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
    return {"matched": True, "request_id": req.id, "attached": attached,
            "applied": True, "reason": ""}


# Изменения, которые уже разобрали. Партнёр показывает окно в сутки, а опрашиваем мы раз
# в пять минут — без этой отметки одно и то же изменение перезапрашивалось бы ~288 раз.
# ponytail: отметка живёт только в памяти процесса — после перезапуска сутки изменений
# пройдут заново. Это безвредно (apply_booking_fact ловит повтор по отпечатку), а окно
# в сутки оставлено намеренно: оно же и страховка на случай простоя сервера.
_seen_changes: set[str] = set()


def poll_and_apply(db: Session) -> dict:
    """Фоновая операция: спросить об изменениях и применить всё, что нашлось.

    Одна поездка применяется ОДИН раз и ЦЕЛИКОМ: билеты и отель приезжают разными
    заказами, а факт (сумма, лимиты, отпечаток) должен собираться по ним вместе — иначе
    каждый заказ обнулял бы пояснение сотрудника и заново слал письма о превышении,
    а в факте оставалась бы стоимость только последнего заказа.
    """
    summary = {"checked": 0, "matched": 0, "unmatched": 0}
    if not settings.CORTEOS_ENABLED:
        return summary

    changes = corteos.list_changed_reserves()
    trips: dict[str, list[str]] = {}   # номер командировки → ключи изменений, которые его дали
    ready: list = []                   # что уже на руках и готово к применению
    for key, id_reserve in changes:
        if key in _seen_changes:
            continue
        parsed = corteos.fetch_reservation(id_reserve=id_reserve)
        if not parsed:
            continue            # сбой партнёра: ключ не отмечаем — спросим в следующий проход
        # Второй запрос — по номеру ПОЕЗДКИ, и он не лишний: по их документации
        # («Универсальный метод выгрузки заказа или командировки», прочитана 31.07)
        # при id_Reserve не равном нулю параметр id_ComplexReserve игнорируется, то есть
        # спросив про заказ, про поездку целиком не спросишь. Мы шлём id_Reserve=0.
        # ponytail: сколько заказов партнёр кладёт в ответ на запрос по одному заказу,
        # документация не говорит. Если в первый день окажется, что там уже вся поездка,
        # второй запрос можно убрать — это сэкономит по запросу на бронь.
        if parsed.trip_number and parsed.trip_number.isdigit():
            trips.setdefault(parsed.trip_number, []).append(key)
        else:
            ready.append(parsed)
            _seen_changes.add(key)   # данные на руках

    for trip, keys in trips.items():
        whole = corteos.fetch_reservation(id_complex=int(trip))
        if not whole:
            # запрос поездки сорвался — ключи НЕ отмечаем, иначе следующие проходы
            # пропустили бы эти изменения и бронь не приехала бы уже никогда
            continue
        ready.append(whole)
        _seen_changes.update(keys)

    for parsed in ready:
        summary["checked"] += 1
        try:
            result = apply_reservation(db, parsed)
        except Exception:
            # сбой на одной брони не должен срывать остальные в этом же проходе
            log.exception("Бронь %s не применена", parsed.trip_number or parsed.outer_id)
            db.rollback()
            continue
        summary["matched" if result["matched"] else "unmatched"] += 1

    # отметку держим ровно по тому, что партнёр ещё показывает, — набор не растёт без конца
    _seen_changes.intersection_update(key for key, _ in changes)
    if summary["checked"]:
        log.info("Опрос поставщика: %s", summary)
    return summary
