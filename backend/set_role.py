# -*- coding: utf-8 -*-
"""Выдать роль учётной записи вручную (пока не подключён Active Directory).

Запуск:  python set_role.py admin@medfarmu.ru admin
Роли:    dept_head, director, office_manager, hr, employee, admin
"""
import sys

from app.models.db import SessionLocal
from app.models.models import User, Role


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    email, role = sys.argv[1].strip().lower(), sys.argv[2].strip()
    if role not in Role.ALL:
        print(f"Неизвестная роль «{role}». Допустимые: {', '.join(Role.ALL)}")
        return 2
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            print(f"Учётная запись {email} не найдена")
            return 1
        user.role = role
        db.commit()
        print(f"{user.full_name} ({email}) — теперь «{Role.TITLES[role]}»")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
