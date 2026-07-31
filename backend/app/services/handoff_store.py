"""Хранилище использованных билетов бесшовного перехода.

Билет одноразовый: первый, кто вставил нонс, билет и потратил. Хранится в базе,
а не в памяти процесса — см. docs/superpowers/specs/2026-07-31-handoff-receiver-design.md.
"""
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.models import HandoffSeen


class DbSeenStore:
    """Протокол SeenStore из библиотеки mfo-sso, только поверх нашей базы."""

    def __init__(self, db: Session):
        self.db = db

    def add_if_absent(self, jti: str, ttl_seconds: int) -> bool:
        """True — билет видим впервые; False — уже был (переигровка)."""
        now = datetime.utcnow()
        # Записи живут минуту, поэтому чистим прямо здесь: отдельная уборка не нужна,
        # а таблица не может вырасти.
        self.db.query(HandoffSeen).filter(HandoffSeen.expires_at < now).delete()
        self.db.add(HandoffSeen(jti=jti, expires_at=now + timedelta(seconds=ttl_seconds)))
        try:
            self.db.commit()
        except IntegrityError:      # такой нонс уже лежит — билет переигрывают
            self.db.rollback()
            return False
        return True
