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
from app.services.employees import resolve_dept_head

router = APIRouter(prefix="/api/employees", tags=["Справочник"])

# Кому показываем категорию лимитов
CATEGORY_ROLES = (Role.DIRECTOR, Role.HR, Role.OFFICE_MANAGER, Role.ADMIN)


@router.get("")
def list_employees(db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)) -> list[dict]:
    """Весь справочник. Сортировка — по отделу, затем по ФИО."""
    employees = db.scalars(
        select(Employee).where(Employee.is_active == True)).all()  # noqa: E712

    show_category = user.role in CATEGORY_ROLES
    rows: list[dict] = []
    for e in sorted(employees, key=lambda x: ((x.department or "яяя"), x.full_name)):
        # Согласующего вычисляем той же функцией, что и рабочий процесс (resolve_dept_head),
        # а не отдельным словарём здесь — иначе правила расходятся (см. ревью).
        head = resolve_dept_head(db, e)
        if head is not None:
            approver = head.full_name
        elif e.is_dept_head or e.category == Employee.CAT_GENDIR:
            approver = "генеральный директор"
        else:
            approver = "руководитель не определён"
        row = {
            "id": e.id,
            "full_name": e.full_name,
            "position": e.position,
            "department": e.department,
            "organization": e.organization,
            "is_dept_head": e.is_dept_head,
            "approver": approver,
        }
        if show_category:
            row["category"] = e.category
            row["category_title"] = Employee.CATEGORY_TITLES.get(e.category, e.category)
        rows.append(row)
    return rows
