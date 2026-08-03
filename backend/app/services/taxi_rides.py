"""Совершённые поездки на такси → в карточку заявки.

Партнёр отдаёт поездки ЗА ПЕРИОД, но не умеет фильтровать по сотруднику, зато у каждой
поездки указан её сотрудник. Поэтому опрос делает ОДИН запрос на всю компанию, а раскладка
по заявкам идёт здесь. Так мы не шлём по запросу на каждую командировку.
"""
import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations import taxi_yandex as taxi
from app.models.models import Request
from app.services.audit import log_action
from app.services.taxi_access import MARGIN

log = logging.getLogger("portal.taxi")


def _as_dict(ride: taxi.TaxiRide) -> dict:
    return {"order_id": ride.order_id, "user_id": ride.user_id,
            "started_at": ride.started_at.isoformat() if ride.started_at else None,
            "finished_at": ride.finished_at.isoformat() if ride.finished_at else None,
            "source": ride.source, "destination": ride.destination,
            "tariff": ride.tariff, "status": ride.status, "cost": ride.cost}


def spread_rides(db: Session, rides: list[taxi.TaxiRide]) -> int:
    """Раскладывает поездки по заявкам. Возвращает число изменённых заявок.

    Поездка попадает в заявку, если совпал сотрудник И дата поездки укладывается в срок
    командировки (с тем же запасом в сутки, что и у выданного доступа). Поездка, не нашедшая
    заявки, пропускается МОЛЧА: у сотрудников бывают и некомандировочные поездки.
    """
    candidates = db.scalars(select(Request).where(Request.taxi_user_id.isnot(None))).all()
    touched = 0
    for req in candidates:
        window_start = req.date_start - MARGIN
        window_end = req.date_end + MARGIN
        mine = []
        for ride in rides:
            if ride.user_id != req.taxi_user_id:
                continue
            when = ride.started_at or ride.finished_at
            if when is None or not (window_start <= when.date() <= window_end):
                continue
            mine.append(ride)
        if not mine:
            continue

        was = {o["order_id"]: o for o in (req.taxi_orders or [])}
        now = dict(was)
        added = priced = 0
        for ride in mine:
            fresh = _as_dict(ride)
            old = was.get(ride.order_id)
            if old is None:
                added += 1
            elif old.get("cost") is None and fresh["cost"] is not None:
                priced += 1
            elif old == fresh:
                continue
            now[ride.order_id] = fresh
        if now == was:
            continue

        req.taxi_orders = sorted(now.values(), key=lambda o: o["started_at"] or "")
        touched += 1
        # В журнал пишем ТОЛЬКО изменение — иначе опрос раз в 15 минут забьёт его повторами.
        if added or priced:
            parts = []
            if added:
                parts.append(f"новых поездок: {added}")
            if priced:
                parts.append(f"появилась стоимость у {priced}")
            log_action(db, "Такси: поездки обновлены", "; ".join(parts), req.id, None)
    return touched


def poll_and_store(db: Session) -> int:
    """Один проход опроса: поездки компании за последние сутки → в заявки."""
    till = datetime.now().astimezone()
    since = till - timedelta(days=1)
    rides = taxi.list_rides(since, till)
    if not rides:
        return 0
    touched = spread_rides(db, rides)
    if touched:
        db.commit()
    return touched
