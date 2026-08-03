"""Адаптер финализации оформления: из данных оформления (BookingData) — «Титул», письма, 1С, СБИС.

Источник данных не важен: сейчас их вводит офис-менеджер вручную, позже придут по API
(integrations/travelmart.py). «Титул» собирается из ДАННЫХ, а не из PDF-билетов.
"""
import logging
from dataclasses import dataclass
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.models import Request, Employee, Decision, Stage, FileRecord
from app.services.pdf_service import TripDates
from app.services.excel_service import store_titul, STORAGE_DIR
from app.services.notify import plan_email, notify_stage
from app.services.audit import log_action
from app.integrations.onec_zup import create_trip_in_1c
from app.services import appsettings


@dataclass
class BookingData:
    passenger: str
    date_departure: date
    date_arrival: date
    destination_city: str
    trip_number: str | None = None
    transport_cost: float | None = None


def _trip_type(db: Session, req: Request):
    emp = db.get(Employee, req.employee_id) if req.employee_id else None
    tt = (emp.organization if emp else None) or (req.payer if req.payer in ("МФД", "МФО") else None)
    return tt, emp


def finalize_from_booking(db: Session, req: Request, booking: BookingData,
                          ticket_pdfs: list[tuple[str, bytes]] | None = None,
                          actor=None) -> dict:
    """Из данных оформления: «Титул» → билеты сотруднику → «Титул» в бухгалтерию →
    уведомление HR → создание в 1С → этап «На подписании в СБИС». Не парсит PDF."""
    # Финализировать можно только заявку на этапе оформления — защита от повторной
    # финализации (в т.ч. от дубля callback, когда подключат API TravelMart).
    if req.stage != Stage.OFFICE_MANAGER:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Финализация доступна только на этапе оформления билетов.")
    trip_type, employee = _trip_type(db, req)
    if trip_type not in ("МФД", "МФО"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Не удалось определить тип (МФД/МФО): сотрудник не найден в справочнике "
                            "или у него не указана организация. Добавьте сотрудника в справочник.")
    if booking.date_arrival < booking.date_departure:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Дата прибытия не может быть раньше даты выбытия.")
    purpose = (req.purpose or "").strip()
    if len(purpose) < 3:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Не указана цель поездки — заполните её в заявке.")

    # Фактические данные брони: сверяем с лимитами и сохраняем расхождение план/факт.
    # Заявка здесь уже согласована, поэтому остановить её нечем — только фиксация.
    # Вид, класс и стоимость проживания у нас по факту не появляются на этом этапе —
    # передаём None, а не плановые значения заявки: иначе в снимок факта попадут
    # плановые цифры, и интерфейс выдаст их за наблюдённые. apply_booking_fact сам
    # подставит плановые значения заявки для проверки лимитов, когда поле факта пусто.
    # Сбой сверки не имеет права прервать финализацию: «Титул», письма и 1С важнее.
    try:
        from app.services.booking_fact import BookingFact, apply_booking_fact
        apply_booking_fact(db, req, BookingFact(
            trip_number=booking.trip_number,
            date_departure=booking.date_departure,
            date_arrival=booking.date_arrival,
            destination_city=booking.destination_city,
            transport_type=None,
            transport_class=None,
            transport_cost=booking.transport_cost,
            accommodation_cost=None,
        ), actor=actor)
    except Exception:
        logging.getLogger("portal.fact").exception(
            "Сверка фактической брони с лимитами не удалась (заявка %s)", req.id)

    # «Титул» из данных (без PDF-парсинга)
    trip = TripDates(date_departure=booking.date_departure, date_arrival=booking.date_arrival,
                     destination_city=booking.destination_city, passenger=booking.passenger,
                     outbound_is_first=True)
    titul_path = store_titul(db, req, trip, trip_type, purpose)

    # PDF-билеты (если переданы) — сохраняем как файлы заявки
    saved_pdfs: list[tuple[str, bytes]] = []
    if ticket_pdfs:
        import re
        dirp = STORAGE_DIR / "requests" / str(req.id); dirp.mkdir(parents=True, exist_ok=True)
        types = [FileRecord.PDF_DEPARTURE, FileRecord.PDF_ARRIVAL]
        from sqlalchemy import select as _sel
        for i, (name, content) in enumerate(ticket_pdfs[:2]):
            safe = re.sub(r'[\\/:*?"<>|]+', "_", name or f"билет_{i+1}.pdf")
            p = dirp / safe; p.write_bytes(content)
            # заменяем старую запись этого типа
            for old in db.scalars(_sel(FileRecord).where(FileRecord.request_id == req.id,
                                   FileRecord.file_type == types[i])).all():
                db.delete(old)
            db.add(FileRecord(request_id=req.id, file_type=types[i], path=str(p), original_name=safe))
            saved_pdfs.append((safe, content))

    if booking.trip_number and not req.external_id:
        req.external_id = booking.trip_number

    # Письма: билеты сотруднику, «Титул» в бухгалтерию, уведомление HR
    emp_atts = saved_pdfs or None
    notify_stage(db, req, "employee",
                 f"Командировка №{req.external_id or req.id}: билеты оформлены",
                 "Командировка оформлена. Билеты — во вложении (если приложены).", None)
    if emp_atts:
        for to in ([req.employee_email] if req.employee_email else []):
            plan_email(db, req.id, to, f"Билеты по командировке №{req.external_id or req.id}",
                       "Билеты по вашей командировке во вложении.", attachments=emp_atts)
    fio = booking.passenger
    if titul_path.exists():
        plan_email(db, req.id, appsettings.get_str(db, "TITUL_EMAIL"), f"Командировка {trip_type}",
                   f"Коллеги, добрый день!\nНаправляю информацию о командировке {fio} ({trip_type}) "
                   f"с {trip.date_departure:%d.%m}–{trip.date_arrival:%d.%m}. Просьба принять в работу. Спасибо!",
                   attachments=[(titul_path.name, titul_path.read_bytes())])
    notify_stage(db, req, "hr",
                 f"Командировка №{req.external_id or req.id}: оформлена",
                 "Командировка оформлена, билеты отправлены сотруднику. Информационно, действий не требуется.",
                 None)

    # Создание в 1С:ЗУП
    onec = create_trip_in_1c(req, employee)

    db.add(Decision(request_id=req.id, stage=Stage.OFFICE_MANAGER,
                    user_id=getattr(actor, "id", None),
                    user_name=getattr(actor, "full_name", None) or "Система (оформление)",
                    decision=Decision.TICKETS_ISSUED, comment=f"Оформлено; тип {trip_type}"))
    db.add(Decision(request_id=req.id, stage=Stage.SBIS_SIGNING, user_id=None,
                    user_name="1С:ЗУП (автоматически)", decision=Decision.VERIFIED,
                    comment=onec.get("status")))
    req.stage = Stage.SBIS_SIGNING
    notify_stage(db, req, "accounting",
                 f"Командировка №{req.external_id or req.id}: оформлена и передана в СБИС",
                 "Командировка оформлена, «Титул» сформирован и отправлен в бухгалтерию, "
                 "создана в 1С:ЗУП и передана в СБИС на подписание. Письмо информативное.",
                 [("Тип", trip_type), ("Создание в 1С:ЗУП", onec.get("status", "—"))])
    log_action(db, "Оформление финализировано: Титул + 1С",
               f"Тип {trip_type}; {onec.get('status', '')}", req.id, actor)
    # Корпоративное такси — ПОСЛЕДНИМ шагом: если Яндекс недоступен, заявка всё равно
    # оформлена, «Титул» собран и документ в 1С создан. Ошибка видна в карточке.
    from app.services.taxi_access import connect_taxi
    connect_taxi(db, req, actor)

    return {"ok": True, "trip_type": trip_type, "onec": onec.get("status", "")}
