"""Таблицы базы данных (по разделу 6.1 CLAUDE.md)."""
from datetime import datetime, date

from sqlalchemy import String, Integer, Text, Date, DateTime, Boolean, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.db import Base


# --- Справочники (строковые константы, чтобы не плодить таблицы) ---

class Role:
    """Роли пользователей. Пока у всех полный доступ (по ТЗ), но роль храним."""
    DEPT_HEAD = "dept_head"            # Руководитель отдела командируемого сотрудника (ТЗ v4.0)
    DIRECTOR = "director"              # Генеральный директор
    OFFICE_MANAGER = "office_manager"  # Офис-менеджер
    HR = "hr"                          # HR-отдел (в цепочке не участвует, но получает уведомления)
    EMPLOYEE = "employee"              # Обычный сотрудник
    ADMIN = "admin"                    # Администратор портала (журнал по системе; позже — группа AD)

    ALL = [DEPT_HEAD, DIRECTOR, OFFICE_MANAGER, HR, EMPLOYEE, ADMIN]

    TITLES = {
        DEPT_HEAD: "Руководитель отдела",
        DIRECTOR: "Генеральный директор",
        OFFICE_MANAGER: "Офис-менеджер",
        HR: "HR-отдел",
        EMPLOYEE: "Сотрудник",
        ADMIN: "Администратор",
    }


class Stage:
    """Внутренние этапы заявки (пользователю показываем статус, а не этап)."""
    DEPT_HEAD_REVIEW = "dept_head_review"  # 1. Согласование руководителем отдела сотрудника (ТЗ v4.0)
    DIRECTOR_REVIEW = "director_review"    # 2. Согласование ген. директором
    OFFICE_MANAGER = "office_manager"      # 3. Оформление билетов (сейчас вручную офис-менеджером,
                                           #    позже — автоматически через API сервиса билетов)
    SBIS_SIGNING = "sbis_signing"          # 4. Создана в 1С → на подписании в СБИС (финальная точка)
    CLOSED = "closed"                      # Завершено (устар. терминал, для старых заявок)
    REJECTED = "rejected"                  # Согласование невозможно (терминальный)

    ORDER = [DEPT_HEAD_REVIEW, DIRECTOR_REVIEW, OFFICE_MANAGER, SBIS_SIGNING]

    TITLES = {
        DEPT_HEAD_REVIEW: "Согласование руководителем отдела",
        DIRECTOR_REVIEW: "Согласование генеральным директором",
        # Офис-менеджер оформляет билеты на TravelMart и вводит данные оформления в портал →
        # финализация (Титул + 1С + СБИС). При подключении API данные придут автоматически.
        OFFICE_MANAGER: "Оформление билетов (офис-менеджер)",
        SBIS_SIGNING: "На подписании в СБИС",
        CLOSED: "Закрыто",
        REJECTED: "Отклонено",
    }


class Status:
    """Три статуса заявки, видимые пользователю (раздел 4 CLAUDE.md)."""
    IN_PROGRESS = "В процессе"
    DONE = "Завершено"
    IMPOSSIBLE = "Согласование невозможно"

    @staticmethod
    def from_stage(stage: str) -> str:
        if stage in (Stage.CLOSED, Stage.SBIS_SIGNING):
            return Status.DONE
        if stage == Stage.REJECTED:
            return Status.IMPOSSIBLE
        return Status.IN_PROGRESS


# --- Таблицы ---

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200))           # ФИО
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(50), default=Role.EMPLOYEE)
    password_hash: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    # Когда человек последний раз входил — колонка на экране «Администрирование → Люди».
    # Пусто = не входил ни разу с тех пор, как учёт ведётся.
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Request(Base):
    """Заявка на командировку."""
    __tablename__ = "requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    external_id: Mapped[str | None] = mapped_column(String(50), index=True)  # № с сайта, напр. 6822975

    # Данные командировки (по образцу письма-отбивки с сайта)
    employee_name: Mapped[str] = mapped_column(String(200))                  # ФИО командируемого
    employee_email: Mapped[str | None] = mapped_column(String(200))
    employee_phone: Mapped[str | None] = mapped_column(String(50))
    destination_city: Mapped[str] = mapped_column(String(200))               # Город назначения
    destination_country: Mapped[str] = mapped_column(String(100), default="Россия")
    date_start: Mapped[date] = mapped_column(Date)                           # Дата выбытия (план)
    date_end: Mapped[date] = mapped_column(Date)                             # Дата прибытия (план)
    budget: Mapped[str | None] = mapped_column(String(50))                   # Бюджет, напр. «10 149 ₽»
    payer: Mapped[str | None] = mapped_column(String(50))                    # За счёт средств: МФД/МФО/ИП Бордей
    route_info: Mapped[str | None] = mapped_column(Text)                     # Описание маршрута/услуг

    # Поля HR (Фаза 2)
    trip_type: Mapped[str | None] = mapped_column(String(10))                # Тип для Excel: МФД или МФО
    purpose: Mapped[str | None] = mapped_column(Text)                        # Цель поездки (вводит HR)

    # --- Цепочка ТЗ v4.0: руководитель отдела + автопроверка лимитов ---
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))  # сотрудник из справочника
    dept_head_name: Mapped[str | None] = mapped_column(String(200))          # ФИО руководителя отдела (кто согласует)
    dept_head_email: Mapped[str | None] = mapped_column(String(200))         # его почта для уведомления
    # Состав поездки (ТЗ v4.0): «билеты» / «отель» / «билеты и отель»
    trip_composition: Mapped[str | None] = mapped_column(String(30))
    # Данные для проверки лимитов (вводит сотрудник при создании; пока API нет — вручную)
    transport_type: Mapped[str | None] = mapped_column(String(20))           # авиа / ж/д / нет
    transport_class: Mapped[str | None] = mapped_column(String(30))          # эконом / плацкарт / купе / СВ / бизнес
    transport_cost: Mapped[float | None] = mapped_column()                   # стоимость билетов, ₽ (для правила МСК↔СПб)
    accommodation_cost: Mapped[float | None] = mapped_column()               # стоимость проживания за сутки, ₽
    over_limit_comment: Mapped[str | None] = mapped_column(Text)             # обязательный комментарий при превышении
    limit_result: Mapped[dict | None] = mapped_column(JSON)                  # снимок результата проверки лимитов

    # Фактические данные о брони (от офис-менеджера, позже — из API партнёра) вместе
    # с пересчитанным на них результатом проверки лимитов. Плановые цифры выше не трогаем —
    # иначе расхождение план/факт будет не с чем сравнить.
    booking_fact: Mapped[dict | None] = mapped_column(JSON)
    fact_over_limit_comment: Mapped[str | None] = mapped_column(Text)        # пояснение по фактическому превышению

    # --- Корпоративное такси (портал открывает доступ, заказ — в приложении Яндекс Go) ---
    taxi_wanted: Mapped[bool] = mapped_column(Boolean, default=False)      # сотрудник попросил
    taxi_user_id: Mapped[str | None] = mapped_column(String(64))           # он же в кабинете Яндекса
    taxi_org: Mapped[str | None] = mapped_column(String(20))               # кабинет: МФД / МФО
    taxi_limit_id: Mapped[str | None] = mapped_column(String(64))
    taxi_status: Mapped[str] = mapped_column(String(30), default="не требуется")
    taxi_error: Mapped[str | None] = mapped_column(Text)                   # причина, понятная человеку
    taxi_orders: Mapped[list | None] = mapped_column(JSON)                 # снимок поездок

    stage: Mapped[str] = mapped_column(String(50), default=Stage.DEPT_HEAD_REVIEW, index=True)
    returned_by_director: Mapped[bool] = mapped_column(Boolean, default=False)  # пометка «возвращена директором»

    # Изменённые/дополненные получатели писем по этапам (ТЗ: «можно менять или добавлять
    # почту на каждом этапе»). Вид: {"director": ["a@b.ru", "c@d.ru"], ...}; пусто = по умолчанию.
    notify_overrides: Mapped[dict | None] = mapped_column(JSON)

    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    decisions: Mapped[list["Decision"]] = relationship(back_populates="request", order_by="Decision.id")

    @property
    def status(self) -> str:
        return Status.from_stage(self.stage)


class Decision(Base):
    """Решение на этапе: согласовано / отказано / возврат / билеты оформлены / закрыто."""
    __tablename__ = "decisions"

    APPROVED = "approved"
    REJECTED = "rejected"
    RETURNED = "returned"
    TICKETS_ISSUED = "tickets_issued"
    CLOSED = "closed"
    VERIFIED = "verified"

    TITLES = {
        APPROVED: "Согласовано",
        REJECTED: "Не согласовано",
        RETURNED: "Возвращено на доработку",
        TICKETS_ISSUED: "Командировка оформлена",
        CLOSED: "Согласование закрыто",
        VERIFIED: "Проверено HR, командировка создана в 1С",
    }

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), index=True)
    stage: Mapped[str] = mapped_column(String(50))                # на каком этапе принято
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    user_name: Mapped[str | None] = mapped_column(String(200))    # ФИО на момент решения
    decision: Mapped[str] = mapped_column(String(30))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    request: Mapped["Request"] = relationship(back_populates="decisions")


class FileRecord(Base):
    """Файлы заявки: PDF-билеты и готовые Excel (Фаза 2)."""
    __tablename__ = "files"

    PDF_DEPARTURE = "pdf_билет_отправление"
    PDF_ARRIVAL = "pdf_билет_прибытие"
    EXCEL_TITUL = "excel_титул"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), index=True)
    file_type: Mapped[str] = mapped_column(String(50))
    path: Mapped[str] = mapped_column(String(500))
    original_name: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AuditLog(Base):
    """Журнал действий: кто, когда, что сделал (раздел 5 CLAUDE.md)."""
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("requests.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    user_name: Mapped[str | None] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(100))
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Employee(Base):
    """Справочник сотрудников (загружается из выгрузок 1С:ЗУП «Штатные сотрудники»).

    Нужен для цепочки ТЗ v4.0: определить отдел сотрудника, его руководителя
    (кто согласует командировку) и категорию лимитов (по должности).
    Ключ сопоставления с 1С — табельный номер.
    """
    # Категории лимитов (правило «должность → категория» подтверждено пользователем 2026-07-15)
    CAT_GENDIR = "gendir"                  # Генеральный директор — всё по факту, не проверяется
    CAT_MANAGEMENT = "management_head"     # Руководство Общества — ж/д СПб ≤ 13 200
    CAT_LEAD = "lead_manager"              # Ведущий менеджер — ж/д СПб ≤ 11 000
    CAT_STAFF = "staff"                    # Старший менеджер / прочие

    CATEGORY_TITLES = {
        CAT_GENDIR: "Генеральный директор (по факту)",
        CAT_MANAGEMENT: "Руководство Общества",
        CAT_LEAD: "Ведущий менеджер",
        CAT_STAFF: "Старший менеджер / прочие",
    }

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200), index=True)
    tab_number: Mapped[str | None] = mapped_column(String(50), index=True)   # табельный номер (ключ к 1С)
    position: Mapped[str | None] = mapped_column(String(300))                # должность по штатному расписанию
    department: Mapped[str | None] = mapped_column(String(200), index=True)  # отдел (из должности, между /.../)
    organization: Mapped[str | None] = mapped_column(String(20))            # МФД / МФО
    category: Mapped[str] = mapped_column(String(30), default=CAT_STAFF)     # категория лимитов
    is_dept_head: Mapped[bool] = mapped_column(Boolean, default=False)       # руководитель своего отдела
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Notification(Base):
    """Журнал писем. Пока SMTP выключен — письма записываются со статусом «запланировано»."""
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("requests.id"), index=True)
    to_email: Mapped[str] = mapped_column(String(300))
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str | None] = mapped_column(Text)
    send_status: Mapped[str] = mapped_column(String(100), default="запланировано (SMTP не подключён)")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class HandoffSeen(Base):
    """Использованные билеты бесшовного перехода: билет одноразовый.

    Хранится в базе, а не в памяти процесса: при нескольких рабочих процессах
    память одного не видна другому, и один билет прошёл бы несколько раз.
    """
    __tablename__ = "handoff_seen"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)   # нонс из билета
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class LimitRule(Base):
    """Нормы командировочных расходов по категории сотрудника.

    Строки генерального директора здесь НЕТ намеренно: его командировки не проверяются,
    проверять нечего. Пустой spb_rail = потолка стоимости ж/д МСК↔СПб нет.
    """
    __tablename__ = "limit_rules"

    category: Mapped[str] = mapped_column(String(30), primary_key=True)
    air_max: Mapped[str] = mapped_column(String(30))          # потолок класса авиабилета
    rail_max: Mapped[str] = mapped_column(String(30))         # потолок класса ж/д
    hotel_msk: Mapped[int] = mapped_column(Integer)           # проживание в Москве, ₽/сутки
    hotel_region: Mapped[int] = mapped_column(Integer)        # проживание в регионах, ₽/сутки
    spb_rail: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Разрешённые классы машин корпоративного такси, через запятую (коды Яндекса).
    # Пустая строка = ограничения нет; NULL = значение ещё не задавали (заполнит seed_limits).
    taxi_classes: Mapped[str | None] = mapped_column(String(200), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


class Setting(Base):
    """Простые значения «ключ → значение». Сегодня одно: суточные по РФ.

    Суточные не зависят от категории сотрудника, поэтому в таблице норм им не место.
    """
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


PER_DIEM_KEY = "per_diem_rf"   # ключ суточных в таблице settings
