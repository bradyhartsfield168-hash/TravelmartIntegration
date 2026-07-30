"""Видимость заявок по роли (модуль 2). Единая точка правил охвата и вкладок.

Охват (что роли РАЗРЕШЕНО видеть):
  - HR, офис-менеджер, администратор — все заявки;
  - директор — заявки на его этапе (director_review) + свои;
  - руководитель отдела — заявки своего отдела + свои;
  - сотрудник — только свои (где он командируемый, по совпадению почты).
Правила используются и списком, и карточкой (защита от доступа к чужой заявке).
"""
from sqlalchemy.orm import Session

from app.models.models import Request, Employee, User, Role, Stage
from app.services.employees import find_employee


def viewer_department(db: Session, user: User) -> str | None:
    """Отдел вошедшего — по ФИО из справочника 1С (связка личность↔отдел)."""
    emp = find_employee(db, user.full_name)
    return emp.department if emp else None


def request_department(db: Session, req: Request) -> str | None:
    """Отдел командируемого в заявке (через ссылку на сотрудника справочника)."""
    if req.employee_id is None:
        return None
    emp = db.get(Employee, req.employee_id)
    return emp.department if emp else None


def is_traveler(user: User, req: Request) -> bool:
    """Вошедший — командируемый в заявке (по совпадению почты)."""
    a = (req.employee_email or "").strip().lower()
    b = (user.email or "").strip().lower()
    return bool(a) and a == b


def in_queue(user: User, req: Request, viewer_dept: str | None, req_dept: str | None) -> bool:
    """Заявка ждёт действия роли вошедшего (вкладка «На согласовании у меня»).
    Есть только у руководителя отдела и директора; у прочих всегда False."""
    if user.role == Role.DIRECTOR:
        return req.stage == Stage.DIRECTOR_REVIEW
    if user.role == Role.DEPT_HEAD:
        return req.stage == Stage.DEPT_HEAD_REVIEW and req_dept is not None and req_dept == viewer_dept
    return False


def can_view(user: User, req: Request, viewer_dept: str | None, req_dept: str | None) -> bool:
    """Разрешено ли вошедшему видеть заявку (охват — защита)."""
    # Администратор портала видит всё как HR, но в согласовании не участвует
    # (в STAGE_ROLES его нет, кнопок этапов не получает).
    if user.role in (Role.HR, Role.OFFICE_MANAGER, Role.ADMIN):
        return True
    if user.role == Role.DIRECTOR:
        return req.stage == Stage.DIRECTOR_REVIEW or is_traveler(user, req)
    if user.role == Role.DEPT_HEAD:
        return (req_dept is not None and req_dept == viewer_dept) or is_traveler(user, req)
    return is_traveler(user, req)  # сотрудник и прочие — только свои


def annotate(db: Session, user: User, req: Request, viewer_dept: str | None) -> dict:
    """Пометки для интерфейса: моя / создана мной / в моей очереди / отдел командируемого."""
    req_dept = request_department(db, req)
    return {
        "is_mine": is_traveler(user, req),
        "is_creator": req.created_by is not None and req.created_by == user.id,
        "in_my_queue": in_queue(user, req, viewer_dept, req_dept),
        "department": req_dept,
    }
