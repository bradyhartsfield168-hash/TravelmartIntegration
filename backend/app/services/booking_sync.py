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
