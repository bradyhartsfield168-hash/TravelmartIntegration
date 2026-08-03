"""Фактические данные о брони: сохранение, пересчёт лимитов, требование пояснения.

Единая точка входа для всего, что приходит извне о РЕАЛЬНОЙ броне. Сегодня её вызывает
ручной ввод офис-менеджера при финализации оформления; когда подключат API Демлинк
(платформа Corteos) — тот же вызов сделает приёмник их сигнала. Вызывающие про лимиты
не знают: функция сама сохраняет факт, пересчитывает и решает, что делать дальше.

Два случая:
  • заявка ещё согласуется → превышение ОСТАНАВЛИВАЕТ её до пояснения сотрудника;
  • заявка уже согласована → билеты куплены, останавливать нечего: только фиксируем.
"""
import logging
from dataclasses import dataclass, asdict
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models.models import Request, Stage, Employee
from app.services.audit import log_action
from app.services.limits import check_limits
from app.services.notify import notify_stage

log = logging.getLogger("portal.fact")

# Этапы, на которых заявка ещё согласуется: здесь превышение по факту останавливает её.
APPROVAL_STAGES = (Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW)
# Терминальные этапы: заявка закрыта, задним числом её не меняем.
FINAL_STAGES = (Stage.REJECTED, Stage.SBIS_SIGNING, Stage.CLOSED)


@dataclass
class BookingFact:
    """Фактические данные о броне. Любое поле может быть пустым — чего нет,
    возьмём из плановых значений заявки."""
    trip_number: str | None = None
    date_departure: date | None = None
    date_arrival: date | None = None
    destination_city: str | None = None
    transport_type: str | None = None
    transport_class: str | None = None
    transport_cost: float | None = None
    accommodation_cost: float | None = None


def _fingerprint(fact: BookingFact) -> str:
    """Отпечаток факта — отличает повторный сигнал от изменившихся данных."""
    return "|".join(str(v) for v in (
        fact.trip_number, fact.date_departure, fact.date_arrival, fact.destination_city,
        fact.transport_type, fact.transport_class, fact.transport_cost,
        fact.accommodation_cost))


def needs_fact_explanation(req: Request) -> bool:
    """Заявка ждёт пояснения: по факту превышение, пояснения нет, и заявка ещё
    согласуется (на закрытой/отклонённой/оформленной заявке останавливать нечего)."""
    snap = req.booking_fact or {}
    exceeded = (snap.get("limit_result") or {}).get("overall") == "exceeded"
    return (bool(exceeded) and not (req.fact_over_limit_comment or "").strip()
            and req.stage in APPROVAL_STAGES)


def _safe_notify(db: Session, req: Request, role_key: str, subject: str, intro: str) -> None:
    """Письмо не должно ронять применение факта (тот же принцип, что у почты и 1С)."""
    try:
        notify_stage(db, req, role_key, subject, intro)
    except Exception:
        log.exception("Письмо о фактической броне не отправлено (заявка %s)", req.id)


def apply_booking_fact(db: Session, req: Request, fact: BookingFact, actor=None) -> dict:
    """Сохраняет факт, пересчитывает лимиты и решает, останавливать ли заявку."""
    if req.stage in FINAL_STAGES:
        log_action(db, "Факт брони не применён",
                   f"заявка на этапе «{Stage.TITLES.get(req.stage, req.stage)}»", req.id, actor)
        return {"applied": False, "overall": None, "blocked": False, "reason": "заявка закрыта"}

    prev = req.booking_fact or {}
    fingerprint = _fingerprint(fact)
    if prev.get("fingerprint") == fingerprint:
        # повтор сигнала: молча выходим, иначе сбросили бы пояснение сотрудника
        log_action(db, "Факт брони: повтор", "данные не изменились — пропущено", req.id, actor)
        return {"applied": False, "overall": (prev.get("limit_result") or {}).get("overall"),
                "blocked": needs_fact_explanation(req), "reason": "повтор"}

    # Категория сотрудника — как при создании заявки.
    employee = db.get(Employee, req.employee_id) if req.employee_id else None
    category = employee.category if employee else Employee.CAT_STAFF

    # Чего нет в факте — берём плановое из заявки, иначе получим ложное «недостаточно данных».
    result = check_limits(
        db,
        category=category,
        destination_city=fact.destination_city or req.destination_city,
        transport_type=fact.transport_type or req.transport_type,
        transport_class=fact.transport_class or req.transport_class,
        transport_cost=(fact.transport_cost if fact.transport_cost is not None
                        else req.transport_cost),
        accommodation_cost=(fact.accommodation_cost if fact.accommodation_cost is not None
                            else req.accommodation_cost),
    )

    req.booking_fact = {
        "fingerprint": fingerprint,
        "received_at": datetime.utcnow().isoformat(timespec="seconds"),
        "fact": {k: (v.isoformat() if isinstance(v, date) else v)
                 for k, v in asdict(fact).items()},
        "limit_result": result,
    }
    # данные изменились — прежнее пояснение к ним больше не относится
    req.fact_over_limit_comment = None

    exceeded = result["overall"] == "exceeded"
    blocked = exceeded and req.stage in APPROVAL_STAGES

    if blocked:
        _safe_notify(db, req, "employee",
                     f"Заявка №{req.id}: превышение лимитов по фактической броне",
                     "По фактическим данным брони обнаружено превышение лимитов. Откройте "
                     "заявку и поясните причину — без пояснения её нельзя согласовать.")
        stage_role = "dept_head" if req.stage == Stage.DEPT_HEAD_REVIEW else "director"
        _safe_notify(db, req, stage_role,
                     f"Заявка №{req.id}: остановлена до пояснения по превышению лимитов",
                     "По фактическим данным брони обнаружено превышение лимитов. Заявка "
                     "остановлена, пока командируемый не пояснит причину.")
        log_action(db, "Факт брони: превышение лимитов",
                   "заявка остановлена до пояснения сотрудника", req.id, actor)
    elif exceeded:
        _safe_notify(db, req, "director",
                     f"Заявка №{req.id}: фактические расходы превысили лимиты",
                     "Командировка уже согласована и оформляется. Фактические данные брони "
                     "превысили лимиты — письмо информационное, действий не требуется.")
        log_action(db, "Факт брони: превышение после согласования",
                   "заявка не останавливается — билеты уже оформляются", req.id, actor)
    else:
        log_action(db, "Факт брони применён", f"итог проверки лимитов: {result['overall']}",
                   req.id, actor)

    return {"applied": True, "overall": result["overall"], "blocked": blocked, "reason": ""}
