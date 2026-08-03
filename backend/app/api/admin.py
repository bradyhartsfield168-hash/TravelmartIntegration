"""Журнал по всей системе (модуль 15) — только для роли «Администратор».

Ограничение не для красоты: общий журнал показывает чужие заявки и адреса,
то есть обходит разграничение видимости из модуля 2. Поэтому доступ к нему
уже, чем «всем участникам согласования».
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import AuditLog, Notification, User, Role
from app.schemas.schemas import RoleIn
from app.services.audit import log_action
from app.services.employees import find_employee

router = APIRouter(prefix="/api/admin", tags=["Администрирование"])


def _require_admin(user: User) -> None:
    if user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Общий журнал доступен только администратору портала.")


@router.get("/audit")
def system_audit(limit: int = 200, offset: int = 0, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)) -> dict:
    """Действия по всей системе, свежие сверху."""
    _require_admin(user)
    limit = max(1, min(limit, 500))
    total = db.scalar(select(func.count(AuditLog.id))) or 0
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc())
                      .limit(limit).offset(max(0, offset))).all()
    return {"total": total, "rows": [
        {"id": r.id, "request_id": r.request_id, "user_name": r.user_name,
         "action": r.action, "details": r.details, "created_at": r.created_at}
        for r in rows]}


@router.get("/notifications")
def system_notifications(limit: int = 200, offset: int = 0, db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)) -> dict:
    """Письма по всей системе, свежие сверху."""
    _require_admin(user)
    limit = max(1, min(limit, 500))
    total = db.scalar(select(func.count(Notification.id))) or 0
    rows = db.scalars(select(Notification).order_by(Notification.id.desc())
                      .limit(limit).offset(max(0, offset))).all()
    return {"total": total, "rows": [
        {"id": r.id, "request_id": r.request_id, "to_email": r.to_email,
         "subject": r.subject, "send_status": r.send_status, "created_at": r.created_at}
        for r in rows]}


@router.get("/users")
def list_users(db: Session = Depends(get_db),
               user: User = Depends(get_current_user)) -> dict:
    """Учётные записи портала для экрана «Люди»."""
    _require_admin(user)
    rows = db.scalars(select(User).order_by(User.full_name)).all()
    return {
        # Список ролей отдаём с сервера, чтобы выпадающий список на экране и проверка
        # здесь не разошлись.
        "roles": [{"value": r, "label": Role.TITLES.get(r, r)} for r in Role.ALL],
        "rows": [{
            "id": u.id, "full_name": u.full_name, "email": u.email,
            "role": u.role, "role_title": Role.TITLES.get(u.role, u.role),
            "is_active": u.is_active,
            "last_login_at": u.last_login_at,
            # Нашлась ли карточка в справочнике 1С. Без неё портал не знает ни отдела,
            # ни категории лимитов — то есть человек не сможет ни согласовать, ни
            # получить проверку лимитов. Показываем это администратору сразу.
            "in_directory": find_employee(db, u.full_name) is not None,
        } for u in rows],
    }


@router.put("/users/{user_id}/role")
def change_role(user_id: int, data: RoleIn, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)) -> dict:
    """Меняет роль учётной записи. Пишет в журнал только настоящее изменение."""
    _require_admin(user)

    if data.role not in Role.ALL:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Неизвестная роль «{data.role}». Допустимо: "
                            + ", ".join(Role.TITLES[r] for r in Role.ALL))

    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Такой учётной записи нет.")

    if target.role == data.role:
        return {"changed": False}

    # Снять с себя последнюю роль администратора — значит запереть раздел от всех:
    # вернуть право можно будет только правкой базы руками.
    if (target.id == user.id and target.role == Role.ADMIN
            and db.scalar(select(func.count(User.id)).where(User.role == Role.ADMIN)) == 1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Вы единственный администратор портала — снять с себя эту роль "
                            "нельзя, иначе раздел «Администрирование» станет недоступен всем. "
                            "Сначала назначьте администратором кого-то ещё.")

    was = Role.TITLES.get(target.role, target.role)
    became = Role.TITLES.get(data.role, data.role)
    target.role = data.role
    log_action(db, "Изменена роль", f"{target.full_name}: {was} → {became}", None, user)
    db.commit()
    return {"changed": True}
