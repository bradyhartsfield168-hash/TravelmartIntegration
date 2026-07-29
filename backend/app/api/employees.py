"""Справочник сотрудников (модуль 15): список для экрана «Справочник».

Данные уже лежат в таблице employees (загружаются из выгрузок 1С при старте).
Категорию лимитов — фактически «ранг» сотрудника — получают только роли,
которые и так работают с лимитами: директор, HR, офис-менеджер, администратор.
Остальным поле не отправляется вовсе (а не прячется в браузере).
"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import Employee, User, Role

router = APIRouter(prefix="/api/employees", tags=["Справочник"])

# Кому показываем категорию лимитов
CATEGORY_ROLES = (Role.DIRECTOR, Role.HR, Role.OFFICE_MANAGER, Role.ADMIN)


@router.get("")
def list_employees(db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)) -> list[dict]:
    """Весь справочник. Сортировка — по отделу, затем по ФИО."""
    employees = db.scalars(
        select(Employee).where(Employee.is_active == True)).all()  # noqa: E712

    # Руководитель на отдел: собираем один раз в память, чтобы не делать
    # отдельный запрос на каждого из ~89 сотрудников.
    head_by_dept: dict[str, str] = {}
    for e in employees:
        if e.is_dept_head and e.department and e.department not in head_by_dept:
            head_by_dept[e.department] = e.full_name

    show_category = user.role in CATEGORY_ROLES
    rows: list[dict] = []
    for e in sorted(employees, key=lambda x: ((x.department or "яяя"), x.full_name)):
        row = {
            "id": e.id,
            "full_name": e.full_name,
            "position": e.position,
            "department": e.department,
            "organization": e.organization,
            "is_dept_head": e.is_dept_head,
            # У самого руководителя отдела согласует сразу директор — руководителя не пишем
            "dept_head_name": None if e.is_dept_head else head_by_dept.get(e.department or ""),
        }
        if show_category:
            row["category"] = e.category
            row["category_title"] = Employee.CATEGORY_TITLES.get(e.category, e.category)
        rows.append(row)
    return rows
