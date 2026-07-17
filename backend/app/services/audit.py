"""Журнал действий: кто, когда, что сделал."""
from sqlalchemy.orm import Session

from app.models.models import AuditLog, User


def log_action(db: Session, action: str, details: str = "",
               request_id: int | None = None, user: User | None = None) -> None:
    db.add(AuditLog(
        request_id=request_id,
        user_id=user.id if user else None,
        user_name=user.full_name if user else None,
        action=action,
        details=details,
    ))
