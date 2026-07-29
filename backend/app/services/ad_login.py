"""Вход через Active Directory: сборка из функций библиотеки mfo-sso.

Почему не берём готовые `authenticate_sso()` / `ldap_authenticate()` библиотеки:
они отказывают человеку, у которого нет ни одной ролевой группы, а нам его надо
пускать как «Сотрудника». В README библиотеки для таких порталов и предусмотрен
`lookup_user()` — личность и группы БЕЗ гейта. Проверку пароля библиотека без
гейта не предоставляет, поэтому она здесь своя, короткая.

Обходной путь «положить в карту ролей группу, где состоят все» не работает:
основная группа домена (Domain Users) в memberOf не попадает.
"""
import json
import logging

from mfo_sso import AdUser, Config, lookup_user, resolve_role

from app.core.config import settings
from app.models.models import Role

log = logging.getLogger("portal.ad")

# Роли, которые может дать группа AD. Остальные — из справочника 1С или по умолчанию.
GROUP_ROLES = (Role.DIRECTOR, Role.HR, Role.OFFICE_MANAGER, Role.ADMIN)


class AdUnavailable(Exception):
    """Каталог AD не отвечает (сеть/сервер) — это НЕ «неверный пароль» и НЕ «не нашли».

    Отдельным типом, чтобы вызывающий код (auth.py) мог честно ответить 503
    вместо того, чтобы говорить «неверный логин или пароль» при аварии сети."""


class TooManyAttempts(Exception):
    """Слишком много неудачных попыток входа по этому логину подряд (см. _check_rate_limit)."""


def _is_connection_error(exc: Exception) -> bool:
    """Сбой СЕТИ/СЕРВЕРА (каталог недоступен), в отличие от неверного пароля или
    прочих ошибок bind (например, неверные сервисные креды — это забота IT)."""
    from ldap3.core.exceptions import LDAPSocketOpenError, LDAPSocketReceiveError, LDAPSocketSendError
    return isinstance(exc, (LDAPSocketOpenError, LDAPSocketReceiveError, LDAPSocketSendError))


# --- Защита от блокировки доменных учёток частыми неверными попытками ---
# ponytail: счётчик в памяти одного процесса. При нескольких процессах/серверах
# понадобится общее хранилище (например Redis) — сейчас портал работает одним процессом.
_RATE_LIMIT_MAX = 5
_RATE_LIMIT_WINDOW_SEC = 5 * 60
_failed_attempts: dict[str, list[float]] = {}


def _check_rate_limit(raw_login: str) -> None:
    """Бросает TooManyAttempts, если по этому логину уже было ≥5 неудач за 5 минут.
    Проверяется ДО обращения к домену — при превышении лимита сеть не трогаем вовсе."""
    import time
    key = normalize_login(raw_login)
    now = time.monotonic()
    attempts = [t for t in _failed_attempts.get(key, []) if now - t < _RATE_LIMIT_WINDOW_SEC]
    _failed_attempts[key] = attempts
    if len(attempts) >= _RATE_LIMIT_MAX:
        raise TooManyAttempts(key)


def _register_failed_attempt(raw_login: str) -> None:
    import time
    _failed_attempts.setdefault(normalize_login(raw_login), []).append(time.monotonic())


def _reset_rate_limit(raw_login: str) -> None:
    _failed_attempts.pop(normalize_login(raw_login), None)


def sso_config() -> Config:
    """Конфиг библиотеки из наших настроек.

    Собираем руками, а не через Config.from_env(): настройки портала живут в
    backend/.env и читаются pydantic-ом, в переменные окружения они не попадают.
    """
    role_map = []
    raw = (settings.MFO_SSO_ROLE_MAP or "").strip()
    if raw:
        try:
            data = json.loads(raw)
        except (ValueError, TypeError) as exc:
            log.error("MFO_SSO_ROLE_MAP: не разобрал JSON (%s) — роли из групп не работают", exc)
            data = {}
        if not isinstance(data, dict):
            log.error("MFO_SSO_ROLE_MAP: ожидается объект {\"роль\": [\"группа\", ...]}, получено %r — роли из групп не работают", data)
            data = {}
        for role, groups in data.items():
            if role not in Role.ALL:
                log.error("MFO_SSO_ROLE_MAP: неизвестная роль %r — роль пропущена. "
                          "Допустимые названия ролей портала: %s", role, ", ".join(Role.ALL))
                continue
            if isinstance(groups, str):
                groups = [groups]
            if not isinstance(groups, list):
                log.error("MFO_SSO_ROLE_MAP: у роли %r ожидается список групп, получено %r — роль пропущена", role, groups)
                continue
            role_map.append((role, frozenset(str(g).strip() for g in groups if str(g).strip())))
    return Config(
        sso_enabled=settings.PROXY_SSO_ENABLED,
        gateway_secret=settings.PROXY_SSO_SECRET,
        ldap_url=settings.LDAP_URL,
        ldap_base_dn=settings.LDAP_BASE_DN,
        ldap_bind_user=settings.LDAP_BIND_USER,
        ldap_bind_password=settings.LDAP_BIND_PASSWORD,
        ldap_upn_suffix=settings.LDAP_UPN_SUFFIX,
        role_map=tuple(role_map),
    )


def normalize_login(value: str) -> str:
    """«MFO\\ivanov.i», «ivanov.i@mfo.local», «Ivanov.I» → «ivanov.i»."""
    value = (value or "").strip()
    if "\\" in value:
        value = value.split("\\", 1)[1]
    if "@" in value:
        value = value.split("@", 1)[0]
    return value.strip().lower()


def check_password(username: str, password: str, dn: str | None = None) -> bool:
    """Проверка доменного пароля: вход в каталог от имени самого человека.

    Предпочитаем bind по `distinguishedName` (dn) — он однозначен вне зависимости от
    того, какой UPN-суффикс реально прописан у учётки (mfo.local / medfarmu.ru / другой).
    Запасной путь — «логин@LDAP_UPN_SUFFIX» — используется, только если dn не передан
    (например, LDAP_UPN_SUFFIX задан явно и его хотят проверить, либо поиск логина dn не отдал).
    """
    username = normalize_login(username)
    cfg = sso_config()
    if not username or not password or not cfg.ldap_configured:
        return False
    if dn:
        bind_user = dn
    else:
        suffix = cfg.upn_suffix
        bind_user = f"{username}@{suffix}" if suffix else username
    try:
        from ldap3 import Connection, NONE, Server
        server = Server(cfg.ldap_url, get_info=NONE, connect_timeout=5)
        conn = Connection(server, user=bind_user, password=password, auto_bind=True, receive_timeout=10)
        conn.unbind()
        return True
    except Exception as exc:  # noqa: BLE001
        if _is_connection_error(exc):
            log.error("AD: каталог недоступен при проверке пароля для %s (%s)", username, exc)
            raise AdUnavailable(str(exc)) from exc
        log.info("AD: пароль не подошёл для %s (%s)", username, exc)
        return False


_LDAP_ESCAPE = {"\\": "\\5c", "*": "\\2a", "(": "\\28", ")": "\\29", "\x00": "\\00"}


def _escape_ldap(value: str) -> str:
    """Экранирование спецсимволов LDAP-фильтра (RFC 4515): ввод из формы входа
    не должен ломать или подменять запрос к каталогу."""
    return "".join(_LDAP_ESCAPE.get(ch, ch) for ch in value)


def find_login_with_dn(raw: str) -> tuple[str, str | None] | None:
    """Настоящий sAMAccountName + distinguishedName по тому, что человек ввёл в форму входа.

    Учётка в каталоге может называться иначе, чем рабочая почта (`ivanov@medfarmu.ru`
    в форме, а в AD — `ivanov.i`). Если во введённом есть «собака» — считаем, что
    ввели почту, и ищем по атрибутам `mail`/`userPrincipalName`. Иначе — ввели сам
    доменный логин, ищем по `sAMAccountName`. Поиск — сервисной учёткой, как в
    `lookup_user` библиотеки mfo-sso.

    distinguishedName нужен, чтобы проверять пароль bind-ом по DN (работает при
    ЛЮБОМ UPN-суффиксе учётки, в отличие от «логин@LDAP_UPN_SUFFIX» — см. check_password).

    Сбой соединения с каталогом (сеть/сервер) бросает AdUnavailable — это НЕ то же
    самое, что «никого не нашли» (обычный случай — None).
    """
    raw = (raw or "").strip()
    if not raw:
        return None
    cfg = sso_config()
    if not cfg.ldap_configured:
        return None
    safe = _escape_ldap(raw)
    # Ограничиваем поиск людьми: атрибут mail есть не только у сотрудников —
    # он есть у групп рассылки, контактов и общих ящиков (в проекте реально
    # существует общий ящик hr@medfarmu.ru). Без этого условия человек, чей
    # адрес совпал с адресом такой записи, мог найтись не тот.
    person = "(objectCategory=person)(objectClass=user)"
    if "@" in raw:
        filt = f"(&{person}(|(mail={safe})(userPrincipalName={safe})))"
    else:
        filt = f"(&{person}(sAMAccountName={safe}))"
    try:
        from ldap3 import SUBTREE, NONE, Connection, Server
        server = Server(cfg.ldap_url, get_info=NONE, connect_timeout=5)
        conn = Connection(server, user=cfg.ldap_bind_user, password=cfg.ldap_bind_password,
                           auto_bind=True, receive_timeout=10)
    except Exception as exc:  # noqa: BLE001
        if _is_connection_error(exc):
            log.error("AD: каталог недоступен при поиске логина (%s)", exc)
            raise AdUnavailable(str(exc)) from exc
        log.warning("AD: сервисный вход в каталог не удался при поиске логина (%s)", exc)
        return None
    try:
        conn.search(cfg.ldap_base_dn, filt, search_scope=SUBTREE, attributes=["sAMAccountName"])
        if not conn.entries:
            return None
        if len(conn.entries) > 1:
            # Порядок выдачи каталога не определён — брать первую наугад нельзя.
            # Несколько совпадений на такой фильтр = неоднозначные данные в
            # каталоге, о них должны узнать IT, а не тихо пускать не того человека.
            log.warning("AD: поиск логина по %r нашёл %d записей вместо одной — отказ",
                        raw, len(conn.entries))
            return None
        entry = conn.entries[0]
        sam = str(entry.sAMAccountName) if getattr(entry, "sAMAccountName", None) else None
        if not sam:
            return None
        dn = getattr(entry, "entry_dn", None) or None
        return sam, dn
    except Exception as exc:  # noqa: BLE001
        if _is_connection_error(exc):
            log.error("AD: каталог недоступен при поиске логина (%s)", exc)
            raise AdUnavailable(str(exc)) from exc
        log.warning("AD: поиск логина по каталогу не удался (%s)", exc)
        return None
    finally:
        conn.unbind()


def find_login(raw: str) -> str | None:
    """Только sAMAccountName (без dn) — для мест, где DN не нужен (check_ad.py и тесты)."""
    result = find_login_with_dn(raw)
    return result[0] if result else None


def _require_ldap_reachable(cfg: Config) -> None:
    """Пробное подключение сервисной учёткой — только чтобы отличить «каталог
    недоступен» от «пользователь не найден». Нужно отдельно от lookup_user:
    библиотека mfo-sso сама ловит сбой сервисного bind-а внутри себя и просто
    возвращает None — снаружи разницы не увидеть, если не проверить связь сами."""
    from ldap3 import Connection, NONE, Server
    try:
        server = Server(cfg.ldap_url, get_info=NONE, connect_timeout=5)
        conn = Connection(server, user=cfg.ldap_bind_user, password=cfg.ldap_bind_password,
                           auto_bind=True, receive_timeout=10)
        conn.unbind()
    except Exception as exc:  # noqa: BLE001
        if _is_connection_error(exc):
            log.error("AD: каталог недоступен (пробное подключение сервисной учёткой): %s", exc)
            raise AdUnavailable(str(exc)) from exc
        # иначе — неверные сервисные креды и т.п., это не «каталог недоступен»


def lookup_ad_user(username: str) -> AdUser | None:
    """Личность и группы из каталога (сервисной учёткой), без запрета по группам.

    Сбой каталога библиотека ловит только на этапе входа сервисной учёткой — сам
    поиск (conn.search) может бросить исключение при обрыве связи. Подстраховано
    здесь, чтобы наружу уходил честный отказ (AdUnavailable), а не молчаливое
    «не нашли» и не «внутренняя ошибка сервера».
    """
    cfg = sso_config()
    if cfg.ldap_configured:
        _require_ldap_reachable(cfg)
    try:
        return lookup_user(normalize_login(username), config=cfg)
    except Exception as exc:  # noqa: BLE001
        if _is_connection_error(exc):
            log.error("AD: каталог недоступен при поиске %s (%s)", username, exc)
            raise AdUnavailable(str(exc)) from exc
        log.warning("AD: каталог недоступен при поиске %s (%s)", username, exc)
        return None


def ad_password_login(raw_login: str, password: str) -> AdUser | None:
    """Полный путь входа по паролю: введённое значение → логин → пароль → данные.

    Сначала находим настоящий sAMAccountName и distinguishedName (форма принимает
    и почту, и логин — они не обязаны совпадать), только потом проверяем пароль
    (bind-ом по DN — работает при любом UPN-суффиксе). Любая неудача (логин не
    нашли / пароль неверный) — None: наружу должен уходить один и тот же честный
    отказ, не подсказывающий, какие учётные записи вообще существуют. Сбой связи
    с каталогом — отдельно, исключением AdUnavailable (см. вызывающий код в auth.py).

    Лимит попыток (защита доменных учёток от блокировки) проверяется ДО обращения
    к домену — при превышении домен вообще не трогаем.
    """
    _check_rate_limit(raw_login)
    found = find_login_with_dn(raw_login)
    if not found:
        _register_failed_attempt(raw_login)
        return None
    login, dn = found
    if not check_password(login, password, dn=dn):
        _register_failed_attempt(raw_login)
        return None
    _reset_rate_limit(raw_login)
    return lookup_ad_user(login)


def resolve_ad_role(groups, config: Config | None = None) -> str | None:
    """Роль по группам AD либо None. Отдельной функцией — чтобы покрыть тестом."""
    return resolve_role(groups, config=config or sso_config())


def portal_role_for(ad: AdUser, db) -> str:
    """Роль в портале: группа AD → справочник 1С → «Сотрудник»."""
    role = ad.role if ad.role in GROUP_ROLES else resolve_ad_role(ad.groups)
    if role in GROUP_ROLES:
        return role
    from app.services.employees import find_employee
    emp = find_employee(db, ad.full_name)
    if emp is not None and emp.is_dept_head:
        return Role.DEPT_HEAD
    return Role.EMPLOYEE


def has_real_email(email: str | None) -> bool:
    """Настоящий адрес, а не подставленный логин."""
    return bool(email) and "@" in email


def email_key(ad: AdUser) -> str:
    """Ключ учётной записи в портале: почта из AD, а если её нет — доменный логин.

    Логин никогда не совпадёт с адресом в заявке, поэтому человек без почты честно
    не увидит чужого и не получит писем «в никуда» (см. has_real_email).
    """
    return (ad.email or "").strip().lower() or normalize_login(ad.username)


def ad_get_or_create(db, ad: AdUser):
    """Учётная запись портала по данным из AD: завести или обновить.

    Роль пересчитывается, только если она «управляется» картой групп AD —
    иначе первая же группа, которую пришлют IT (пусть для одной-единственной
    роли), выключила бы защиту сразу для ВСЕХ ролей: директор, HR и
    офис-менеджер, которых в карту ещё не внесли, при следующем входе стали
    бы «Сотрудниками». Правило: (1) роль «Администратор», выданную вручную
    (set_role.py), вход не понижает никогда; (2) если ТЕКУЩАЯ роль
    пользователя — одна из тех, что раздаёт карта, пересчитываем (человека
    могли убрать из группы — права должны уйти); (3) если роль, вычисленная
    по группам, входит в набор ролей из групп (GROUP_ROLES), назначаем её
    (человека в группу добавили); (4) иначе роль не трогаем — карта пока
    ничего не знает про эту роль. Новым пользователям роль всё равно
    ставится (как и раньше — «Сотрудник», либо руководитель отдела по 1С).
    """
    import secrets
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError
    from app.core.security import hash_password
    from app.models.models import User

    key = email_key(ad)
    user = db.scalar(select(User).where(User.email == key))

    # Почта в AD появилась ПОЗЖЕ логина: раньше учётку завели с email=логин
    # (см. email_key), теперь у человека настоящая почта и ключ поиска другой —
    # без этой подстраховки при каждом появлении почты заводилась бы вторая
    # учётка, а вся история решений оставалась на первой.
    if user is None and has_real_email(ad.email):
        login_key = normalize_login(ad.username)
        if login_key and login_key != key:
            user = db.scalar(select(User).where(User.email == login_key))
            if user is not None:
                user.email = key

    cfg = sso_config()
    role = portal_role_for(ad, db)
    if user is None:
        user = User(
            full_name=ad.full_name or key, email=key, role=role,
            # локального пароля нет: вход только через домен
            password_hash=hash_password(secrets.token_urlsafe(24)),
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            # Два одновременных первых входа одного человека — гонка на
            # уникальности почты. Учётку уже завёл параллельный запрос:
            # откатываем свою попытку и читаем то, что получилось.
            db.rollback()
            user = db.scalar(select(User).where(User.email == key))
            if user is None:
                raise
    else:
        if ad.full_name and ad.full_name != user.full_name:
            from app.services.employees import find_employee
            if find_employee(db, ad.full_name) is not None:
                # ФИО из каталога есть в справочнике 1С — берём его (свежее и проверенное).
                user.full_name = ad.full_name
            elif user.full_name and find_employee(db, user.full_name) is not None:
                # В домене часто короткая форма ФИО (без отчества) — от справочника
                # 1С зависят отдел, руководитель и письма согласования. Если каталог
                # даёт форму, которой в справочнике нет, а прежняя форма в справочнике
                # ЕСТЬ — оставляем прежнюю, чтобы не потерять связку со справочником.
                log.warning(
                    "AD: ФИО из каталога %r не найдено в справочнике 1С, оставляю прежнее "
                    "ФИО учётной записи %r (оно в справочнике есть)",
                    ad.full_name, user.full_name,
                )
            else:
                # Ни то, ни другое ФИО не в справочнике — лучше свежие данные, чем никакие.
                user.full_name = ad.full_name
        if user.role != Role.ADMIN:
            roles_in_map = {r for r, _ in cfg.role_map}
            if user.role in roles_in_map:
                # Текущая роль — из тех, что раздаёт карта: могли убрать из группы.
                user.role = role
            elif role in GROUP_ROLES:
                # Новая роль пришла из группы AD — человека туда добавили.
                user.role = role
            else:
                log.warning(
                    "Роль пользователя %s (%s, текущая роль %s) картой групп AD не "
                    "управляется — не тронута",
                    user.email, ad.username, user.role,
                )
    db.flush()
    return user
