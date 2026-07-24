"""Заглушка приёма данных оформления от API TravelMart (Corteos).

Когда подключат API, сюда придёт callback с данными оформления. Функция маппит их в BookingData
и вызывает тот же адаптер, что и ручной ввод офис-менеджера. Пока НЕ активна (нет API).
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
