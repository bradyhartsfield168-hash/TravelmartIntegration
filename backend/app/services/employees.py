"""Справочник сотрудников: загрузка из выгрузок 1С:ЗУП, определение отдела,
категории лимитов и руководителя отдела (цепочка ТЗ v4.0).

Правило «должность → категория лимитов» подтверждено пользователем 2026-07-15:
  • «Генеральный директор»                → gendir (по факту, не проверяется);
  • содержит «ведущий»                     → lead_manager (ж/д СПб ≤ 11 000);
  • содержит «руководитель»/«директор»/
    «заместитель руководителя»/«начальник» → management_head (ж/д СПб ≤ 13 200);
  • всё остальное                          → staff (Старший менеджер / прочие).

Формат выгрузки: столбцы «Имя | Таб. номер | Должность /Отдел/».
Отдел извлекается из должности между последними «/.../».
Табельный номер — ключ сопоставления с 1С.
"""
import re

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.models.models import Employee


def normalize_name(name: str) -> str:
    """ФИО к единому виду для сравнения: без лишних пробелов, нижний регистр, ё→е."""
    return re.sub(r"\s+", " ", (name or "").strip()).lower().replace("ё", "е")


def category_for(position: str) -> str:
    """Категория лимитов по должности (правило выше)."""
    p = (position or "").lower()
    if "генеральн" in p and "директор" in p:
        return Employee.CAT_GENDIR
    if "ведущий" in p:
        return Employee.CAT_LEAD
    if any(k in p for k in ("руководител", "директор", "начальник")):
        return Employee.CAT_MANAGEMENT
    return Employee.CAT_STAFF


def extract_department(position: str) -> str | None:
    """Отдел из должности: берём текст между последними «/.../»."""
    m = re.search(r"/([^/]+)/\s*$", position or "")
    return m.group(1).strip() if m else None


def is_department_head(position: str) -> bool:
    """Руководитель отдела — тот, чья должность начинается со слова «Руководитель»."""
    return (position or "").strip().lower().startswith("руководител")


def upsert_employee(db: Session, full_name: str, tab_number: str | None,
                    position: str | None, organization: str) -> Employee:
    """Добавляет/обновляет сотрудника в справочнике (ключ — табельный номер, иначе ФИО)."""
    emp = None
    if tab_number:
        emp = db.scalar(select(Employee).where(Employee.tab_number == tab_number,
                                               Employee.organization == organization))
    if emp is None:
        emp = db.scalar(select(Employee).where(
            func.lower(Employee.full_name) == normalize_name(full_name),
            Employee.organization == organization))
    if emp is None:
        emp = Employee()
        db.add(emp)
    emp.full_name = full_name.strip()
    emp.tab_number = (tab_number or "").strip() or None
    emp.position = (position or "").strip() or None
    emp.department = extract_department(position)
    emp.organization = organization
    emp.category = category_for(position)
    emp.is_dept_head = is_department_head(position)
    emp.is_active = True
    return emp


def load_from_xlsx(db: Session, path: str, organization: str) -> int:
    """Загружает выгрузку «Штатные сотрудники» (столбцы Имя | Таб.номер | Должность)."""
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active
    count = 0
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i == 0:  # шапка
            continue
        name = (str(row[0]).strip() if row[0] else "")
        if not name:
            continue
        tab = str(row[1]).strip() if len(row) > 1 and row[1] else None
        position = str(row[2]).strip() if len(row) > 2 and row[2] else None
        upsert_employee(db, name, tab, position, organization)
        count += 1
    db.commit()
    return count


def find_employee(db: Session, full_name: str, organization: str | None = None) -> Employee | None:
    """Находит сотрудника по ФИО (при указании организации — предпочитает её).

    Сравнение регистронезависимое и в Python: SQLite lower() не работает с кириллицей,
    поэтому фильтруем не в SQL, а перебором (справочник небольшой).
    """
    name = normalize_name(full_name)
    matches = [e for e in db.scalars(select(Employee).where(Employee.is_active == True)).all()
               if normalize_name(e.full_name) == name]
    if not matches:
        return None
    if organization:
        for m in matches:
            if m.organization == organization:
                return m
    return matches[0]


def resolve_canonical_name(db: Session, full_name: str) -> str | None:
    """Каноническое (полное) ФИО из справочника 1С по ФИО из каталога AD.

    Каталог AD часто отдаёт короткую форму («Фамилия Имя», без отчества) — учётка
    заводится с ней при первом входе, а отдел/руководитель/лимиты и роль
    «руководитель отдела» определяются по СПРАВОЧНИКУ, где ФИО обычно полное.
    Поэтому: сначала ищем точное совпадение; если не нашли — совпадение «короткая
    форма — начало полного ФИО», и только если так нашёлся РОВНО ОДИН человек
    (иначе рискуем перепутать однофамильцев с разными отчествами). Если совпадений
    0 или больше 1 — каноническое ФИО считается ненайденным (возвращаем None).
    """
    name = normalize_name(full_name)
    if not name:
        return None
    employees = db.scalars(select(Employee).where(Employee.is_active == True)).all()
    for e in employees:
        if normalize_name(e.full_name) == name:
            return e.full_name
    prefix = name + " "
    matches = [e for e in employees if normalize_name(e.full_name).startswith(prefix)]
    return matches[0].full_name if len(matches) == 1 else None


def find_user_by_name(db: Session, full_name: str):
    """Находит пользователя (учётку) по ФИО — регистронезависимо, в Python."""
    from app.models.models import User
    name = normalize_name(full_name)
    for u in db.scalars(select(User)).all():
        if normalize_name(u.full_name) == name:
            return u
    return None


def resolve_dept_head(db: Session, employee: Employee) -> Employee | None:
    """Руководитель отдела сотрудника (кто согласует его командировку).

    Возвращает None, если руководитель не нужен: сам сотрудник — руководитель отдела
    или ген. директор (тогда согласует сразу директор), либо отдел/руководитель не найден.
    """
    if employee is None or employee.is_dept_head or employee.category == Employee.CAT_GENDIR:
        return None
    if not employee.department:
        return None
    # Руководитель того же отдела; сначала в той же организации, потом в любой
    # (руководитель сотрудника МФД может числиться в списке МФО).
    heads = db.scalars(select(Employee).where(
        Employee.department == employee.department,
        Employee.is_dept_head == True,
        Employee.id != employee.id,
        Employee.is_active == True)).all()
    if not heads:
        return None
    for h in heads:
        if h.organization == employee.organization:
            return h
    return heads[0]


def resolve_traveler_email(db: Session, full_name: str) -> str | None:
    """Почта командируемого по ФИО: заведённая учётка по ФИО → None.

    Поиск по корпоративному каталогу (раньше — через самописный AD-модуль)
    сюда вернётся на библиотеке mfo-sso (следующие шаги работы).
    """
    return ((u := find_user_by_name(db, full_name)) and u.email) or None
