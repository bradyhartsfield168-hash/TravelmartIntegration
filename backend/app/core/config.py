"""Настройки приложения. Значения берутся из файла .env (секреты — только там)."""
import ipaddress
import secrets

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # База данных: сейчас SQLite (файл рядом с сервером), позже — PostgreSQL.
    # Для перехода достаточно поменять эту строку в .env.
    DATABASE_URL: str = "sqlite:///./mfo.db"

    # Ключ для подписи JWT-токенов (пропусков). В бою задаётся в .env стабильным
    # значением (одна длинная случайная строка). Если .env нет — генерируем случайный
    # ключ на каждый запуск: подделать пропуск нельзя, но при перезапуске все входят заново.
    SECRET_KEY: str = secrets.token_urlsafe(48)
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
    ONEC_TRIPS_PATH: str = "/hs/trips/create"             # адрес метода (без /create будет 404)
    ONEC_USER: str = "МихайловВ"                          # логин 1С (Basic-авторизация)
    ONEC_PASSWORD: str = ""                               # пароль 1С — только в .env
    ONEC_TIMEOUT: int = 20
    # Кто утверждает расчёт командировки в 1С (поле «Расчет утвердил» документа).
    ONEC_APPROVER: str = "Курбатова Оксана"

    # --- Вход через Active Directory (библиотека mfo-sso) ---
    # AD_LOGIN_ENABLED=false — портал работает на локальных паролях, как раньше.
    # При true локальные пароли не действуют вообще: вход только через домен.
    # Включать ТОЛЬКО после успешной проверки `python check_ad.py <логин> <пароль>`,
    # иначе в портал не сможет войти никто.
    AD_LOGIN_ENABLED: bool = False
    LDAP_URL: str = "ldap://192.168.1.249"
    LDAP_BASE_DN: str = "DC=mfo,DC=local"
    LDAP_BIND_USER: str = ""       # сервисная учётка на чтение каталога — от IT
    LDAP_BIND_PASSWORD: str = ""
    LDAP_UPN_SUFFIX: str = ""      # пусто — выведется из LDAP_BASE_DN (mfo.local)
    # Соответствие «группа AD → роль портала», JSON. Названия групп — от IT.
    # Пример: {"director": ["Директора"], "hr": ["Отдел кадров"]}
    MFO_SSO_ROLE_MAP: str = ""
    # Точечные исключения по доменному логину, JSON: роль и/или почта в обход каталога.
    # Нужны там, где каталог не отвечает на вопрос: у генерального директора нет группы
    # «директор» (по группам он попал бы в администраторы) и не заполнена почта.
    # Пример: {"bordey.n": {"role": "director", "email": "nikolay.bordey@medfarmu.ru"}}
    AD_LOGIN_OVERRIDES: str = ""
    # Путь «единый вход» (человек уже вошёл в Windows): включается, когда IT
    # поставят перед порталом привратник Apache с ключом домена.
    PROXY_SSO_ENABLED: bool = False
    PROXY_SSO_SECRET: str = ""

    # --- Авточтение почты (Путь 1): № командировки и PDF-билеты из писем TravelMart ---
    # Программа сама читает ящик hr@ по IMAP, достаёт из письма-отбивки номер командировки
    # и вложенные PDF-билеты, подставляет их в заявку — сотрудник не вводит ничего вручную.
    # Пока MAIL_IMAP_ENABLED=false — чтение не запускается. Данные для включения — от IT
    # (включённый IMAP на Exchange + пароль ящика). Порт: 993 (SSL) или 143 (STARTTLS).
    MAIL_IMAP_ENABLED: bool = False
    MAIL_IMAP_HOST: str = "mail.mfo.local"      # адрес почтового сервера (Exchange) — уточнить у IT
    MAIL_IMAP_PORT: int = 993
    MAIL_IMAP_SSL: bool = True                  # True=993/SSL, False=143/STARTTLS
    MAIL_IMAP_USER: str = "hr@medfarmu.ru"      # ящик, который читаем
    MAIL_IMAP_PASSWORD: str = ""                # пароль ящика — только в .env
    MAIL_IMAP_FOLDER: str = "INBOX"
    # Отправители писем-отбивок/билетов (через запятую); пусто = не фильтровать по отправителю.
    # ⚠️ Домены СТАРОГО поставщика (TravelMart/Vipservice) — с ним больше не работаем
    # (решение владельца 2026-07-30). Вписать домен, с которого шлёт письма Демлинк,
    # иначе фильтр отсеет настоящие отбивки. Пусто = принимать письма от кого угодно.
    MAIL_TRAVELMART_SENDERS: str = "travelmart.ru,smart.travelmart.ru,vipservice.ru,advantage"
    MAIL_POLL_SECONDS: int = 120                # как часто опрашивать ящик (фоновая задача)

    # --- Резервные копии (база + документы заявок) ---
    # Копия кладётся в отдельный каталог с меткой времени: backups/2026-07-27_1830/.
    # Работает фоновой задачей внутри портала: планировщик Windows недоступен (нет прав
    # администратора). Сбой копирования никогда не роняет портал — только запись в журнал.
    BACKUP_ENABLED: bool = True
    BACKUP_DIR: str = ""                # пусто = <корень проекта>/backups
    BACKUP_KEEP: int = 14               # сколько копий хранить; 0 или меньше — хранить все
    BACKUP_INTERVAL_HOURS: int = 24     # как часто делать копию
    BACKUP_EXTRA_DIR: str = ""          # запасной каталог (сетевая папка); пусто = не дублировать

    # --- Демлинк (платформа Corteos): чтение брони и переход с предзаполнением ---
    # Пока CORTEOS_ENABLED=false портал в сеть не ходит вовсе. Для включения нужны от
    # партнёра ДВЕ вещи: учётка на чтение (LOGIN/PASSWORD) и ключ группы для перехода
    # (GROUP_ID/GROUP_KEY). Адреса ниже — демо-среда, они же указаны в их документации.
    CORTEOS_ENABLED: bool = False
    CORTEOS_AUTH_URL: str = "https://stage1.corteos.ru/XmlGate/V3/Authorization.asmx"
    CORTEOS_ORDERS_URL: str = "https://stage1.corteos.ru/XmlGate/EndCustomer/EndCustomerAPI.asmx"
    # Адрес перехода — по https: в запросе уходит ключ договора (GroupSecurityKey), по http
    # он шёл бы открытым текстом. Прежняя запись «у демо-стенда только http» ошибочна —
    # 31.07 проверено, хост отвечает и по https, и их же документация (раздел SSO, «частые
    # вопросы») называет тестовой средой именно https://test.sso.corteos.ru/.
    # Боевой адрес партнёра — https://prd.sso.corteos.ru/XmlGate/DataService.asmx.
    # Если адрес всё же окажется на http, портал пишет предупреждение в журнал при каждом
    # переходе (см. build_sso_link) — эту защиту не снимать.
    CORTEOS_SSO_URL: str = "https://test.sso.corteos.ru/XmlGate/DataService.asmx"
    CORTEOS_PORTAL_URL: str = ""        # адрес личного кабинета: на него ведёт ссылка перехода
    CORTEOS_LOGIN: str = ""             # почта учётной записи — только в .env
    CORTEOS_PASSWORD: str = ""          # пароль — только в .env
    CORTEOS_GROUP_ID: int = 0           # id_Group от партнёра
    CORTEOS_GROUP_KEY: str = ""         # GroupSecurityKey — только в .env
    CORTEOS_POLL_SECONDS: int = 300     # как часто спрашивать об изменениях
    CORTEOS_TIMEOUT: int = 30

    # --- Бесшовный переход с корпоративного портала (portal.medfarmu.ru) ---
    # Корпоративный портал подписывает одноразовый билет и перенаправляет человека к нам.
    # Нужен тем, у кого нет рабочего доменного пароля (в частности генеральному директору:
    # его учётная запись в домене заперта). Пустой секрет = приём выключен.
    PORTAL_HANDOFF_SECRET: str = ""        # общий секрет с корпоралом — только в .env
    PORTAL_HANDOFF_AUDIENCE: str = ""      # короткое имя нашего сервиса, оно же в подписи
    # Какие способы входа принимаем. По умолчанию только доменный пароль: аварийная
    # учётная запись корпоративного портала существует на случай «домен недоступен»
    # и не должна быть ключом ко всем сервисам компании.
    HANDOFF_ALLOWED_VIA: str = "ldap"      # через запятую; при нужде: "ldap,breakglass"
    # Из каких сетей принимаем переход (через запятую, вид 192.168.1.0/24).
    # Пусто = не ограничивать; для боевой работы заполнить.
    HANDOFF_ALLOWED_SUBNETS: str = ""
    # Адрес корпоративного портала — для подсказки на странице входа. Пусто = не показывать.
    PORTAL_URL: str = ""

    # --- Кто, кроме генерального директора и администраторов, вправе править лимиты ---
    # Почты через запятую. Отдельную роль для этого не заводим: роль в портале одна,
    # и выдав её, например, Кабановой, мы отняли бы у неё право согласовывать за свой отдел.
    LIMITS_EDITORS: str = ""

    # --- Корпоративное такси (Яндекс Такси Бизнес) ---
    # Портал НЕ заказывает машину: он открывает сотруднику корпоративную оплату на срок
    # командировки, заказ тот делает в приложении Яндекс Go.
    # Ключ СВОЙ у каждого юр. лица: такси оплачивается с кабинета того, чьи это деньги.
    # У GreenEmpire (бывш. «ИП Бордей») кабинета нет — такси ему недоступно.
    TAXI_ENABLED: bool = False
    TAXI_TOKEN_MFD: str = ""             # OAuth-токен кабинета МФД — только в .env
    TAXI_TOKEN_MFO: str = ""             # OAuth-токен кабинета МФО — только в .env
    TAXI_CLIENT_ID_MFD: str = ""         # если у токена несколько кабинетов; пусто = не слать
    TAXI_CLIENT_ID_MFO: str = ""
    TAXI_BASE_URL: str = "https://b2b-api.go.yandex.ru/integration/2.0"
    TAXI_TIMEOUT: int = 30
    TAXI_POLL_SECONDS: int = 900         # как часто читать поездки (они не горят)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


def split_list(raw: str) -> list[str]:
    """Настройка «через запятую» → список непустых значений.

    Одна функция на все места: проверка при старте и проверка во время работы обязаны
    разбирать настройку ОДИНАКОВО, иначе портал стартует с настройкой, которая в работе
    означает совсем другое (например «  » — как строка непустая, а сетей в ней ноль).
    """
    return [item.strip() for item in (raw or "").split(",") if item.strip()]


# Способы входа, которые вообще бывают в билете (см. mfo_sso/handoff.py): доменный
# пароль и аварийная учётка корпоративного портала.
HANDOFF_VIA_KNOWN = ("ldap", "breakglass")


def validate_handoff_config(s: "Settings") -> None:
    """«Полконфига хуже, чем никакого» (тот же принцип, что в Config.validate() библиотеки
    mfo-sso — см. .sso-ref/src/mfo_sso/config.py). Половинчатые или небезопасные настройки
    перехода не должны молча заработать наполовину: портал обязан упасть при старте с
    понятным сообщением, а не отвечать всем «Ссылка недействительна» без объяснения причины.

    Вызывается один раз при импорте модуля (см. вызов ниже) и отдельно в тестах —
    на отдельно собранном Settings(...), без побочных эффектов для живого процесса.
    """
    problems: list[str] = []
    if s.PORTAL_HANDOFF_SECRET and not s.PORTAL_HANDOFF_AUDIENCE:
        problems.append(
            "PORTAL_HANDOFF_SECRET задан, но PORTAL_HANDOFF_AUDIENCE пуст "
            "(нужно короткое имя этого сервиса — оно же внутри подписи билета)"
        )
    if s.PORTAL_HANDOFF_AUDIENCE and not s.PORTAL_HANDOFF_SECRET:
        problems.append("PORTAL_HANDOFF_AUDIENCE задан, но PORTAL_HANDOFF_SECRET пуст")
    if s.PORTAL_HANDOFF_SECRET and s.PORTAL_HANDOFF_AUDIENCE:
        # Требуем непустой РАЗОБРАННЫЙ список сетей (split_list — та же функция, что
        # разбирает настройку в работе), а не непустую сырую строку: "  " (пробелы) молча
        # выключил бы ограничение по сети, а "," — наоборот запер бы всех.
        parsed = split_list(s.HANDOFF_ALLOWED_SUBNETS)
        if not parsed:
            problems.append(
                "приём перехода включён (задан PORTAL_HANDOFF_SECRET), но HANDOFF_ALLOWED_SUBNETS "
                "пуст (в том числе если состоит только из пробелов и/или запятых) — билет "
                "прошёл бы из любой сети либо не прошёл бы ни из какой. Впишите подсеть офиса, "
                "например 192.168.1.0/24"
            )
        else:
            # Не только «непусто», но и разбирается: опечатка вида HANDOFF_ALLOWED_SUBNETS=офис
            # иначе стартует молча, а дальше КАЖДЫЙ переход отвечает «сеть запрещена» без
            # намёка на то, что причина — в настройке, а не в человеке.
            bad = []
            for item in parsed:
                try:
                    ipaddress.ip_network(item, strict=False)
                except ValueError:
                    bad.append(item)
            if bad:
                problems.append(
                    "HANDOFF_ALLOWED_SUBNETS содержит нераспознанные подсети: "
                    + ", ".join(repr(b) for b in bad) + " (нужен вид 192.168.1.0/24)"
                )
        # Опечатка в способах входа («ldp» вместо «ldap») иначе стартует молча, а дальше
        # КАЖДЫЙ переход отвергается — с виду без причины: такого способа не бывает
        # ни в одном билете.
        via = split_list(s.HANDOFF_ALLOWED_VIA)
        bad_via = [v for v in via if v not in HANDOFF_VIA_KNOWN]
        if not via or bad_via:
            problems.append(
                "HANDOFF_ALLOWED_VIA задан неверно (" + (s.HANDOFF_ALLOWED_VIA or "пусто")
                + "): допустимы только " + ", ".join(HANDOFF_VIA_KNOWN)
            )
    if problems:
        raise RuntimeError("Настройки бесшовного перехода (PORTAL_HANDOFF_*) некорректны: "
                           + "; ".join(problems))


settings = Settings()
validate_handoff_config(settings)
