"""Настройки, которые можно менять из раздела «Администрирование».

Правило одно: есть строка в таблице settings — берём её; нет строки — берём значение
из .env (объект core.config.settings). Отсюда же и «сброс»: удалить строку — значит
вернуться к тому, что записано в файле.

⚠️ Значения этих настроек читать ТОЛЬКО через функции этого модуля. Обращение к
settings.EMAIL_ENABLED напрямую в обход слоя означает, что переключатель на экране
щёлкает, а поведение не меняется — самая обидная из возможных поломок, потому что
выглядит как работающая.
"""
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import Setting

# Слова, которые считаем за «включено». Значение в базе хранится строкой, потому что
# таблица settings — общая «ключ → значение», отдельного столбца под булево там нет.
TRUE_WORDS = {"1", "true", "yes", "on", "да", "вкл"}


class Field:
    """Описание редактируемой настройки: как показать на экране и как проверить.

    kind: bool · url · email · email_or_empty · emails
    """

    def __init__(self, key: str, title: str, kind: str, hint: str = ""):
        self.key, self.title, self.kind, self.hint = key, title, kind, hint


# Белый список. Ключ совпадает с именем настройки в .env — чтобы не заводить второй
# словарь имён, который рано или поздно разойдётся с первым. Ключа здесь нет —
# эндпоинт сохранения его не примет (защита от «сохраню-ка я сюда SECRET_KEY»).
EDITABLE = [
    Field("EMAIL_ENABLED", "Рассылка писем", "bool",
          "Выключено — письма записываются в журнал заявки, но никуда не уходят."),
    Field("NOTIFY_TEST_REDIRECT", "Тестовый получатель писем", "email_or_empty",
          "Если адрес указан — ВСЕ письма уходят только на него, настоящий получатель "
          "виден в журнале. Для боевой работы поле должно быть пустым."),
    Field("APP_BASE_URL", "Адрес портала для ссылок в письмах", "url",
          "С него начинаются кнопки «Открыть заявку» в письмах."),
    Field("TITUL_EMAIL", "Куда отправлять «Титул»", "email",
          "Адрес бухгалтерской компании."),
    Field("LIMITS_EDITORS", "Кому разрешено править лимиты", "emails",
          "Почты через запятую. Генеральный директор и администраторы правят и без "
          "этого списка."),
]
BY_KEY = {f.key: f for f in EDITABLE}


def env_value(key: str) -> str:
    """Значение настройки, как оно записано в .env, в том же виде, что и в базе.

    Булевы настройки в базе всегда хранятся строкой «true»/«false» (см. validate
    ниже) — bool(True) в Python выглядит как «True», и сравнение «что было» с
    «что в файле» на экране и в журнале расходилось бы только регистром буквы.
    """
    raw = getattr(settings, key, "")
    if isinstance(raw, bool):
        return "true" if raw else "false"
    return str(raw or "")


def get_str(db: Session, key: str) -> str:
    """Строковое значение настройки: из базы, иначе из .env."""
    row = db.get(Setting, key)
    if row is not None:
        return row.value
    return env_value(key)


def get_bool(db: Session, key: str) -> bool:
    """Выключатель: из базы, иначе из .env."""
    row = db.get(Setting, key)
    if row is not None:
        return row.value.strip().lower() in TRUE_WORDS
    return bool(getattr(settings, key, False))


def validate(key: str, raw: str) -> str:
    """Проверяет значение и приводит его к виду, в котором оно ляжет в базу.

    Возвращает готовую строку либо бросает ValueError с текстом для человека.
    """
    field = BY_KEY.get(key)
    if field is None:
        raise ValueError(f"Настройка «{key}» не меняется через портал — только в файле .env.")

    value = (raw or "").strip()

    if field.kind == "bool":
        return "true" if value.lower() in TRUE_WORDS else "false"

    if field.kind == "url":
        if not value.startswith(("http://", "https://")):
            raise ValueError("Адрес портала должен начинаться с http:// или https://")
        return value.rstrip("/")

    if field.kind == "email":
        if "@" not in value:
            raise ValueError("Нужен почтовый адрес (со знаком @)")
        return value

    if field.kind == "email_or_empty":
        if value and "@" not in value:
            raise ValueError("Нужен почтовый адрес (со знаком @) или пустое поле")
        return value

    if field.kind == "emails":
        parts = [p.strip() for p in value.replace(";", ",").split(",") if p.strip()]
        bad = [p for p in parts if "@" not in p]
        if bad:
            raise ValueError(f"Не похоже на почтовые адреса: {', '.join(bad)}")
        return ", ".join(parts)

    raise ValueError(f"Неизвестный тип настройки: {field.kind}")
