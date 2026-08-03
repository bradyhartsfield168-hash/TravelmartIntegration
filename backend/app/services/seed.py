"""Предзаведение пользователей.

Самостоятельной регистрации в сервисе НЕТ (решение от 2026-07-08):
пользователей будут заводить централизованно через Active Directory (Фаза 5).
До этого момента известные сотрудники создаются автоматически при старте сервера
с временным паролем из настройки DEFAULT_USER_PASSWORD (backend/.env).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.models import User, Role, LimitRule, Setting, PER_DIEM_KEY
from app.services.limits import DEFAULT_RULES, DEFAULT_PER_DIEM

# Штатные участники процесса (из CLAUDE.md, раздел 9).
# Цепочка ТЗ v4.0: согласует руководитель отдела сотрудника. Пока нет AD/ручного
# заведения всех руководителей — заводим тестовую учётку dept_head; реальных
# руководителей отделов подключим позже (AD или создание администратором).
# ⚠️ ФИО тестового руководителя = реальный руководитель из справочника 1С: с модуля 5
# согласовать можно только заявки СВОЕГО отдела, а отдел определяется по ФИО.
STAFF = [
    ("Виноградов Алексей Евгеньевич", "dept.head@medfarmu.ru", Role.DEPT_HEAD),
    ("Бордей Николай", "nikolay.bordey@medfarmu.ru", Role.DIRECTOR),
    ("Захарченко Ирина", "irina.yudina@medfarmu.ru", Role.OFFICE_MANAGER),
    ("HR-отдел", "hr@medfarmu.ru", Role.HR),
    # Служебная учётная запись портала (не сотрудник компании), а не реальный человек.
    # При подключении Active Directory роль администратора будет приходить из
    # группы AD, а не заводиться здесь.
    ("Администратор портала", "admin@medfarmu.ru", Role.ADMIN),
]


def seed_users(db: Session) -> None:
    """Создаёт штатных пользователей, если их ещё нет (по email)."""
    default_password = getattr(settings, "DEFAULT_USER_PASSWORD", None) or "test123456"
    for full_name, email, role in STAFF:
        exists = db.scalar(select(User).where(User.email == email))
        if exists is None:
            db.add(User(
                full_name=full_name,
                email=email,
                role=role,
                password_hash=hash_password(default_password),
            ))
        elif exists.full_name != full_name:
            # ФИО служебных учёток задаётся здесь: от него зависит связка с
            # справочником 1С (отдел, лимиты). Пароль и роль не трогаем.
            exists.full_name = full_name
    db.commit()


def seed_employees(db: Session) -> None:
    """Загружает справочник сотрудников из выгрузок 1С (backend/data/employees),
    если он ещё пуст. Позже данные будут браться из 1С:ЗУП по HTTP-сервису.
    """
    import os
    from app.models.models import Employee
    from app.services.employees import load_from_xlsx

    if db.scalar(select(Employee.id)) is not None:
        return  # справочник уже заполнен — не трогаем
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "employees")
    files = [("mfd.xlsx", "МФД"), ("mfo.xlsx", "МФО")]
    for filename, org in files:
        path = os.path.join(base, filename)
        if os.path.exists(path):
            load_from_xlsx(db, path, org)


def seed_limits(db: Session) -> None:
    """Заполняет нормы командировочных расходов и суточные, если их ещё нет.

    Существующие строки НЕ трогаем: иначе каждый перезапуск портала затирал бы
    правки, сделанные через экран «Справочник → Лимиты».
    """
    for category, norms in DEFAULT_RULES.items():
        row = db.get(LimitRule, category)
        if row is None:
            db.add(LimitRule(category=category, **norms))
        elif row.taxi_classes is None:
            # Колонка классов такси появилась позже остальных норм (03.08.2026): у строк,
            # заведённых до неё, значение пустое. Заполняем ОДИН раз — дальше правки
            # владельца не трогаем (пустая строка «без ограничения» уже не None).
            row.taxi_classes = norms["taxi_classes"]
    if db.get(Setting, PER_DIEM_KEY) is None:
        db.add(Setting(key=PER_DIEM_KEY, value=str(DEFAULT_PER_DIEM)))
    db.commit()
