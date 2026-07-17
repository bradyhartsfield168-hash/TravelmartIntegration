"""Настройки приложения. Значения берутся из файла .env (секреты — только там)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # База данных: сейчас SQLite (файл рядом с сервером), позже — PostgreSQL.
    # Для перехода достаточно поменять эту строку в .env.
    DATABASE_URL: str = "sqlite:///./mfo.db"

    # Ключ для подписи JWT-токенов (пропусков). В бою — длинная случайная строка в .env.
    SECRET_KEY: str = "dev-secret-key-заменить-в-бою"
    TOKEN_LIFETIME_HOURS: int = 12

    # Временный пароль автоматически заводимых штатных пользователей (до Active Directory).
    DEFAULT_USER_PASSWORD: str = "test123456"

    # Почта (Фаза 3). Пока выключена: письма только записываются в журнал.
    EMAIL_ENABLED: bool = False
    SMTP_HOST: str = "smtp.yandex.ru"
    SMTP_PORT: int = 465
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""

    # Адрес нашего веб-приложения (для кликабельных ссылок в письмах)
    APP_BASE_URL: str = "http://localhost:5173"

    # Куда отправлять готовый Excel «Титул» (бухгалтерская компания, из памятки HR)
    TITUL_EMAIL: str = "titul_205@mail.ru"

    # ТЕСТОВЫЙ режим почты: если указан адрес — ВСЕ письма уходят только на него
    # (настоящий получатель записывается в журнал). Для боевой работы оставить пустым!
    NOTIFY_TEST_REDIRECT: str = ""

    # --- Интеграция с 1С:ЗУП (создание документа «Командировка» по HTTP-сервису) ---
    # Пока выключено: при ONEC_ENABLED=false вызов идёт «в холостую» (заглушка),
    # заявка проходит дальше, а в журнал пишется, что 1С не подключена.
    ONEC_ENABLED: bool = False
    ONEC_BASE_URL: str = "http://wins2019_1/zup-test"   # адрес публикации базы
    ONEC_TRIPS_PATH: str = "/hs/trips"                    # корневой URL нашего HTTP-сервиса
    ONEC_USER: str = "МихайловВ"                          # логин 1С (Basic-авторизация)
    ONEC_PASSWORD: str = ""                               # пароль 1С — только в .env
    ONEC_TIMEOUT: int = 20

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
