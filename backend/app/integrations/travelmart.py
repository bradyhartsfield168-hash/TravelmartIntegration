"""Заглушка приёма данных оформления от API Corteos (TravelMart/Vipservice).

По документации Corteos (изучена 2026-07-24, ориентир: docs/«Corteos API — ориентир и вопросы»):
- их Callback — это СИГНАЛ, а не посылка данных: получив сигнал, клиент САМ забирает данные
  методом GetReservationDetailsV3 (авторизация — JWT Bearer);
- заявка матчится по OuterId — это НАШ номер заявки, который мы передаём им при создании
  командировки (SSO/DataService); их собственный номер храним справочно в external_id.

Реальный обработчик (когда дадут доступ): сигнал(OuterId) → найти заявку → GetReservationDetailsV3
→ собрать BookingData → finalize_from_booking (адаптер уже готов и защищён от дубля callback
guard-ом по этапу). Пока НЕ активен — данные вводит офис-менеджер вручную.
"""
from datetime import date

from sqlalchemy.orm import Session

from app.models.models import Request
from app.services.booking_finalize import BookingData, finalize_from_booking


def on_booking_callback(db: Session, req: Request, payload: dict) -> dict:
    """Маппит payload API → BookingData → finalize_from_booking. Заглушка под будущий API."""
    booking = BookingData(
        passenger=payload.get("passenger") or req.employee_name,
        date_departure=date.fromisoformat(payload["date_departure"]),
        date_arrival=date.fromisoformat(payload["date_arrival"]),
        destination_city=payload.get("destination_city") or req.destination_city,
        trip_number=payload.get("trip_number"),
        transport_cost=payload.get("transport_cost"),
    )
    pdfs = payload.get("ticket_pdfs")  # список (имя, байты), когда появится
    return finalize_from_booking(db, req, booking, ticket_pdfs=pdfs)
