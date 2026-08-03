"""Схемы запросов/ответов API (что принимаем и что отдаём наружу)."""
from datetime import datetime, date

from pydantic import BaseModel, EmailStr, Field, field_validator

# Допустимые значения (см. CLAUDE.md разделы 1а и 2.1)
# Юр. лица компании. «ИП Бордей» — прежнее название GreenEmpire: из выбора оно убрано,
# но на входе принимается, иначе перестали бы открываться и сохраняться старые заявки.
PAYERS = {"МФД", "МФО", "GreenEmpire", "ИП Бордей"}
TRIP_COMPOSITIONS = {"только билеты", "только отель", "билеты и отель"}


# --- Пользователи и вход ---
# (Схемы регистрации нет: пользователей заводит система/администратор, не сами сотрудники.)

class LoginIn(BaseModel):
    # Не EmailStr: при входе через AD сюда попадает и доменный логин (ivanov.i),
    # не только почта — pydantic отклонил бы его 422-й ошибкой раньше, чем дошло
    # бы до наших проверок в auth.py.
    email: str = Field(min_length=1, max_length=254)
    password: str


class UserOut(BaseModel):
    id: int
    full_name: str
    email: str
    role: str
    role_title: str

    model_config = {"from_attributes": True}


class TokenOut(BaseModel):
    access_token: str
    user: UserOut


# --- Заявки ---

class RequestCreateIn(BaseModel):
    """Ручной ввод данных заявки (режим manual — по образцу письма с сайта)."""
    external_id: str | None = None
    employee_name: str = Field(min_length=3, max_length=200)
    employee_email: EmailStr | None = None
    employee_phone: str | None = None
    destination_city: str = Field(min_length=2, max_length=200)
    destination_country: str = "Россия"
    date_start: date
    date_end: date
    budget: str | None = None
    payer: str | None = None          # МФД / МФО / ИП Бордей (для закрывающих документов)
    route_info: str | None = None
    # Цель поездки — выбирает СОТРУДНИК при создании (ТЗ v2.5), идёт в Excel
    purpose: str = Field(min_length=3, max_length=200)
    # --- Состав поездки и данные для автопроверки лимитов (ТЗ v4.0) ---
    trip_composition: str | None = None       # «билеты» / «отель» / «билеты и отель»
    transport_type: str | None = None         # авиа / ж/д / нет
    transport_class: str | None = None        # эконом / плацкарт / купе / СВ / бизнес
    transport_cost: float | None = None       # стоимость билетов, ₽
    accommodation_cost: float | None = None   # стоимость проживания за сутки, ₽
    over_limit_comment: str | None = None     # обязателен, если есть превышение лимитов
    # Корпоративное такси: сотрудник решает сам. Отказался — сможет подключить позже кнопкой.
    taxi_wanted: bool = False

    @field_validator("payer")
    @classmethod
    def _check_payer(cls, v: str | None) -> str | None:
        if v is not None and v not in PAYERS:
            raise ValueError(f"Недопустимый плательщик. Разрешено: {', '.join(sorted(PAYERS))}")
        return v

    @field_validator("trip_composition")
    @classmethod
    def _check_trip_composition(cls, v: str | None) -> str | None:
        if v is not None and v not in TRIP_COMPOSITIONS:
            raise ValueError(f"Недопустимый состав поездки. Разрешено: {', '.join(sorted(TRIP_COMPOSITIONS))}")
        return v


class DecisionOut(BaseModel):
    id: int
    stage: str
    stage_title: str
    user_name: str | None
    decision: str
    decision_title: str
    comment: str | None
    created_at: datetime


class TimelineStep(BaseModel):
    """Один шаг «хода согласования» для интерфейса."""
    stage: str
    stage_title: str
    state: str          # ожидается / текущий / согласовано / отказано / возвращено / оформлено / закрыто
    user_name: str | None = None
    comment: str | None = None
    decided_at: datetime | None = None


class RequestOut(BaseModel):
    id: int
    external_id: str | None
    employee_name: str
    employee_email: str | None
    employee_phone: str | None
    destination_city: str
    destination_country: str
    date_start: date
    date_end: date
    budget: str | None
    payer: str | None
    route_info: str | None
    trip_type: str | None
    purpose: str | None
    stage: str
    stage_title: str
    status: str
    returned_by_director: bool
    notify_overrides: dict[str, list[str]] | None = None  # изменённые получатели писем
    # --- Цепочка ТЗ v4.0 ---
    employee_id: int | None = None
    dept_head_name: str | None = None
    dept_head_email: str | None = None
    trip_composition: str | None = None
    transport_type: str | None = None
    transport_class: str | None = None
    transport_cost: float | None = None
    accommodation_cost: float | None = None
    over_limit_comment: str | None = None
    limit_result: dict | None = None
    # Фактическая бронь: снимок факта + пересчёт лимитов, пояснение и признак «ждём пояснения»
    booking_fact: dict | None = None
    fact_over_limit_comment: str | None = None
    needs_fact_explanation: bool = False
    # Корпоративное такси: попросил ли сотрудник, подключено ли, и совершённые поездки
    taxi_wanted: bool = False
    taxi_org: str | None = None
    taxi_status: str = "не требуется"
    taxi_error: str | None = None
    taxi_orders: list | None = None
    # Пометки видимости (модуль 2): проставляются в списке и карточке
    is_mine: bool = False
    is_creator: bool = False
    in_my_queue: bool = False
    department: str | None = None
    created_at: datetime
    updated_at: datetime


class RequestDetailOut(RequestOut):
    decisions: list[DecisionOut]
    timeline: list[TimelineStep]


class ActionIn(BaseModel):
    """Действие на текущем этапе заявки."""
    action: str                      # approve / reject / return / tickets_issued / close
    comment: str | None = None
    expected_stage: str | None = None  # защита от двойных нажатий: какой этап видел пользователь


class FactCommentIn(BaseModel):
    """Пояснение сотрудника, почему фактическая бронь превысила лимиты."""
    comment: str


class TaxiConnectIn(BaseModel):
    """Ручное подключение корпоративного такси; телефон можно уточнить прямо здесь."""
    phone: str | None = None


# --- Нормы командировочных расходов (вкладка «Справочник → Лимиты») ---

class LimitRuleIn(BaseModel):
    """Строка норм по категории (то, что пришло с экрана «Лимиты»)."""
    category: str
    air_max: str
    rail_max: str
    hotel_msk: int = Field(ge=0, le=1_000_000)
    hotel_region: int = Field(ge=0, le=1_000_000)
    spb_rail: int | None = Field(default=None, ge=0, le=1_000_000)
    taxi_classes: str = ""      # коды классов через запятую; пусто = без ограничения


class LimitsIn(BaseModel):
    """Вкладка «Лимиты» целиком: кнопка «Сохранить» одна, значит и запрос один.

    Допустимость самих слов классов проверяет эндпоинт: списки живут
    в services/limits.py, и тянуть сервис в схемы ради этого не надо.
    """
    per_diem: int = Field(ge=0, le=100_000)
    rules: list[LimitRuleIn]


class RoleIn(BaseModel):
    """Новая роль учётной записи (экран «Администрирование → Люди»)."""
    role: str


class SettingIn(BaseModel):
    """Одна настройка. value=None означает «сбросить к значению из файла .env»."""
    key: str
    value: str | None = None


class SettingsIn(BaseModel):
    """Вкладка «Настройки» целиком: кнопка «Сохранить» одна, значит и запрос один."""
    items: list[SettingIn]
