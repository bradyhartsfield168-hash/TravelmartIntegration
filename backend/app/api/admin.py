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
