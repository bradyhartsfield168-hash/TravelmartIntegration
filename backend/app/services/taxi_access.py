"""Корпоративное такси: открыть сотруднику оплату на срок командировки.

Портал не заказывает машину — он только выдаёт доступ. Срок доступа равен датам поездки,
поэтому закрывать его вручную не нужно и забыть закрыть невозможно.
"""
import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from app.integrations import taxi_yandex as taxi
from app.models.models import Employee, Request
from app.services.audit import log_action
from app.services.limits import taxi_classes_for

log = logging.getLogger("portal.taxi")

STATUS_NONE = "не требуется"
STATUS_OK = "подключено"
STATUS_ERROR = "ошибка"

# Запас в сутки с каждой стороны: выезд бывает ранним утром, возвращение — поздним вечером,
# и человек не должен остаться без оплаченной машины из-за границы суток.
MARGIN = timedelta(days=1)


def connect_taxi(db: Session, req: Request, actor=None) -> dict:
    """Открывает доступ к корпоративному такси по заявке. Ошибку НЕ выбрасывает наружу:
    сбой у Яндекса не должен отменять уже согласованную командировку."""
    if not req.taxi_wanted:
        req.taxi_status = STATUS_NONE
        return {"status": STATUS_NONE}
    if req.taxi_status == STATUS_OK and req.taxi_limit_id:
        # Второй лимит на того же человека — гарантированная путаница: какой из них
        # действует, пришлось бы выяснять человеку.
        return {"status": STATUS_OK, "already": True}

    # Юр. лицо решает, из какого кабинета открывать оплату. Нет кабинета — нет такси.
    # Проверяем ЗДЕСЬ, а не только при создании заявки: юр. лицо могли поменять после
    # согласования, и тогда мы обратились бы не в тот кабинет.
    # Два разных случая, и путать их нельзя: у GreenEmpire кабинета нет и не будет,
    # а у МФД/МФО кабинет есть — просто ключ ещё не вписан в настройки. Человек должен
    # понимать, ждать ему или это отказ навсегда.
    org = (req.payer or "").strip()
    if not org:
        req.taxi_status, req.taxi_error = STATUS_ERROR, (
            "В заявке не выбрано юридическое лицо — неизвестно, из какого кабинета "
            "открывать корпоративную оплату.")
        return {"status": STATUS_ERROR, "error": req.taxi_error}
    if org not in taxi.TAXI_ORGS:
        req.taxi_status, req.taxi_error = STATUS_ERROR, (
            f"У юр. лица «{org}» нет кабинета корпоративного такси.")
        return {"status": STATUS_ERROR, "error": req.taxi_error}
    if taxi.token_for(org) is None:
        req.taxi_status, req.taxi_error = STATUS_ERROR, (
            f"Кабинет корпоративного такси для «{org}» ещё не подключён — "
            "не задан ключ доступа. Обратитесь к администратору портала.")
        return {"status": STATUS_ERROR, "error": req.taxi_error}

    phone = taxi.normalize_phone(req.employee_phone)
    if not phone:
        req.taxi_status, req.taxi_error = STATUS_ERROR, (
            "Не указан телефон сотрудника — без него корпоративное такси не подключить.")
        return {"status": STATUS_ERROR, "error": req.taxi_error}

    employee = db.get(Employee, req.employee_id) if req.employee_id else None
    category = employee.category if employee else Employee.CAT_STAFF
    classes = taxi_classes_for(db, category)

    try:
        limit_id = taxi.create_limit(
            title=f"Командировка №{req.id}: {req.destination_city}",
            classes=classes,
            start=req.date_start - MARGIN, end=req.date_end + MARGIN, org=org)
        user_id = taxi.find_user_by_phone(phone, org)
        if user_id:
            taxi.attach_limit(user_id, limit_id, org)
        else:
            user_id = taxi.create_user(req.employee_name, phone, req.employee_email,
                                       limit_id, org)
    except taxi.TaxiError as exc:
        log.warning("Такси по заявке %s не подключено: %s", req.id, exc)
        req.taxi_status, req.taxi_error = STATUS_ERROR, str(exc)
        log_action(db, "Такси не подключено", str(exc), req.id, actor)
        return {"status": STATUS_ERROR, "error": str(exc)}

    req.taxi_user_id, req.taxi_limit_id, req.taxi_org = user_id, limit_id, org
    req.taxi_status, req.taxi_error = STATUS_OK, None
    shown = ", ".join(taxi.TAXI_CLASSES.get(c, c) for c in classes) or "без ограничения"
    log_action(db, "Такси подключено",
               f"{org}; {shown}; с {(req.date_start - MARGIN).strftime('%d.%m.%Y')} "
               f"по {(req.date_end + MARGIN).strftime('%d.%m.%Y')}", req.id, actor)
    return {"status": STATUS_OK, "classes": classes, "org": org}
