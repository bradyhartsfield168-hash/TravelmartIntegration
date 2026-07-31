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
# DEPT_HEAD здесь потому, что в домене оказалось чистое соглашение об именах групп
# («Sales_department_head», «OAD_head» и т.п.) — это более надёжный источник, чем
# должность в справочнике 1С. Справочник остаётся запасным путём: у кого группы
# «…_head» нет, руководителя по-прежнему определяем по нему (см. portal_role_for).
GROUP_ROLES = (Role.DIRECTOR, Role.HR, Role.DEPT_HEAD, Role.OFFICE_MANAGER, Role.ADMIN)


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


def _service_bind(cfg: Config):
    """Подключается к каталогу СЕРВИСНОЙ учёткой (для поиска логина и чтения данных).

    Бросает AdUnavailable в ДВУХ случаях: каталог недоступен по сети, ИЛИ сама
    сервисная учётка не смогла войти (неверный пароль и т.п. — LDAPBindError).
    Раньше вторая причина тихо превращалась в «пользователя не нашли», и человек,
    который просто пытается войти своим верным паролем, получал обманчивое
    «неверный логин или пароль» — хотя настоящая причина в том, что сломана
    сервисная учётка на стороне IT. Здесь обе причины — честный отказ с явной
    строкой в журнале, чтобы её было видно отдельно от «пользователь не найден»."""
    from ldap3 import Connection, NONE, Server
    from ldap3.core.exceptions import LDAPBindError
    try:
        server = Server(cfg.ldap_url, get_info=NONE, connect_timeout=5)
        return Connection(server, user=cfg.ldap_bind_user, password=cfg.ldap_bind_password,
                           auto_bind=True, receive_timeout=10)
    except LDAPBindError as exc:
        log.error("AD: сервисная учётная запись не смогла войти в каталог "
                  "(проверьте логин/пароль сервисной учётки в настройках): %s", exc)
        raise AdUnavailable(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        if _is_connection_error(exc):
            log.error("AD: каталог недоступен (сервисное подключение): %s", exc)
            raise AdUnavailable(str(exc)) from exc
        raise


# --- Защита от блокировки доменных учёток частыми неверными попытками ---
# ponytail: счётчик в памяти одного процесса. При нескольких процессах/серверах
# понадобится общее хранилище (например Redis) — сейчас портал работает одним процессом.
#
# Считаем по ПАРЕ «адрес обратившегося + логин», а не по одному логину: логин —
# это рабочая почта, её знает любой коллега, и счётчик по одному логину позволял
# ПОСТОРОННЕМУ, который просто знает чужой адрес, пятью запросами закрыть
# человеку вход на 5 минут (и повторять это бесконечно) — с ЕГО собственного
# компьютера тоже. С парой «адрес+логин» чужие запросы копят свой отдельный
# счётчик и не трогают счётчик настоящего пользователя.
# Числа подобраны под РЕАЛЬНУЮ политику домена mfo.local (прочитана из каталога
# 30.07.2026): блокировка после 3 неудачных попыток, длительность 10 минут, окно
# подсчёта 10 минут. Наш предел обязан быть НИЖЕ доменного, иначе смысла в нём нет:
# при пределе 5 третья неудачная попытка уже уходила в домен и запирала учётку —
# ровно то, что этот ограничитель должен предотвращать. Пропускаем 2 попытки,
# третью не отдаём домену вовсе. Окно не короче доменного (иначе наш счётчик
# обнулится раньше доменного, и следующие попытки снова дойдут до блокировки).
# Если IT поменяют политику домена — поменять и здесь.
_RATE_LIMIT_MAX = 2
_RATE_LIMIT_WINDOW_SEC = 10 * 60
_failed_attempts: dict[str, list[float]] = {}


def _rate_limit_key(raw_login: str, client_addr: str) -> str:
    return f"{(client_addr or '').strip()}|{normalize_login(raw_login)}"


def _purge_stale_attempts(now: float) -> None:
    """Чистит из словаря записи старше окна — по ВСЕМ парам адрес+логин, не только
    по текущей. Без этого при переборе случайных логинов/адресов словарь рос бы
    неограниченно (записи, чьё окно давно прошло, никогда бы не удалялись)."""
    for key in list(_failed_attempts.keys()):
        fresh = [t for t in _failed_attempts[key] if now - t < _RATE_LIMIT_WINDOW_SEC]
        if fresh:
            _failed_attempts[key] = fresh
        else:
            _failed_attempts.pop(key, None)


def _check_rate_limit(raw_login: str, client_addr: str) -> None:
    """Бросает TooManyAttempts, если с этого адреса по этому логину уже было
    ≥5 неудач за 5 минут. Проверяется ДО обращения к домену — при превышении
    лимита сеть не трогаем вовсе."""
    import time
    now = time.monotonic()
    _purge_stale_attempts(now)
    key = _rate_limit_key(raw_login, client_addr)
    if len(_failed_attempts.get(key, [])) >= _RATE_LIMIT_MAX:
        raise TooManyAttempts(key)


def _register_failed_attempt(raw_login: str, client_addr: str) -> None:
    import time
    key = _rate_limit_key(raw_login, client_addr)
    _failed_attempts.setdefault(key, []).append(time.monotonic())


def _reset_rate_limit(raw_login: str, client_addr: str) -> None:
    _failed_attempts.pop(_rate_limit_key(raw_login, client_addr), None)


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
    from ldap3 import SUBTREE
    try:
        conn = _service_bind(cfg)
    except AdUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001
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
    недоступен/не настроен» от «пользователь не найден». Нужно отдельно от
    lookup_user: библиотека mfo-sso сама ловит сбой сервисного bind-а внутри себя
    и просто возвращает None — снаружи разницы не увидеть, если не проверить связь
    сами. Неверные сервисные креды — та же «недоступность» (см. _service_bind)."""
    try:
        conn = _service_bind(cfg)
    except AdUnavailable:
        raise
    except Exception:  # noqa: BLE001 — прочие сбои бинда здесь не считаем недоступностью
        return
    conn.unbind()


def _strip_service_host(email: str | None) -> str | None:
    """Служебный домен `exchange.` в адресе → настоящий рабочий адрес.

    В каталоге у части сотрудников почта записана как `имя@exchange.medfarmu.ru`
    (служебный адрес Exchange), а работают и получают письма они на `имя@medfarmu.ru`.
    Без этой поправки один человек завёл бы в портале ВТОРУЮ учётную запись: ключ
    учётной записи — почта (см. email_key), и служебный адрес не совпал бы с рабочим.
    """
    if not email or "@" not in email:
        return email
    name, _, host = email.rpartition("@")
    if host.lower().startswith("exchange."):
        host = host[len("exchange."):]
    return f"{name}@{host}"


def ad_login_overrides() -> dict[str, dict]:
    """Точечные исключения по логину из настройки AD_LOGIN_OVERRIDES (см. config.py).

    Кривой JSON — не отказ во входе: пишем в журнал и работаем без исключений, как
    и с картой ролей. Иначе опечатка в настройке закрыла бы вход всем сразу."""
    raw = (settings.AD_LOGIN_OVERRIDES or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError as exc:
        log.error("AD_LOGIN_OVERRIDES: не разобрал JSON (%s) — исключения по логину не работают", exc)
        return {}
    if not isinstance(data, dict):
        log.error("AD_LOGIN_OVERRIDES: ожидается объект {\"логин\": {...}}, получено %r", data)
        return {}
    result: dict[str, dict] = {}
    for login, over in data.items():
        if not isinstance(over, dict):
            log.error("AD_LOGIN_OVERRIDES: у логина %r ожидается объект, получено %r — пропущен", login, over)
            continue
        role = over.get("role")
        if role is not None and role not in GROUP_ROLES:
            log.error("AD_LOGIN_OVERRIDES: у логина %r неизвестная роль %r — роль пропущена. Доступны: %s",
                      login, role, ", ".join(GROUP_ROLES))
            over = {k: v for k, v in over.items() if k != "role"}
        result[normalize_login(login)] = over
    return result


# Второй бит поля userAccountControl = «учётная запись отключена» (галочка в оснастке AD).
_UF_ACCOUNTDISABLE = 2


def is_disabled_in_ad(username: str) -> bool:
    """Отключена ли учётная запись в домене (уволенный сотрудник и т.п.).

    Библиотека mfo-sso поле `userAccountControl` не читает, поэтому спрашиваем каталог
    сами. Не смогли прочитать (сбой связи, нет прав) — считаем, что НЕ отключена: иначе
    любая заминка каталога заперла бы всех разом; в журнал уходит предупреждение.
    """
    cfg = sso_config()
    if not cfg.ldap_configured:
        return False
    from ldap3 import SUBTREE
    try:
        conn = _service_bind(cfg)
    except Exception as exc:  # noqa: BLE001
        log.warning("AD: не проверили признак отключения у %s (%s)", username, exc)
        return False
    try:
        conn.search(cfg.ldap_base_dn, f"(sAMAccountName={_escape_ldap(username)})",
                    search_scope=SUBTREE, attributes=["userAccountControl"])
        if not conn.entries:
            return False
        raw = getattr(conn.entries[0], "userAccountControl", None)
        if not raw:
            # Каталог ответил, а признака в записи нет: скорее всего сервисной учётке
            # урезали права на это поле. Молча считать «включена» нельзя — иначе проверка
            # навсегда станет пустышкой, и никто этого не заметит.
            log.warning("AD: у записи %s нет поля userAccountControl — проверить права "
                        "сервисной учётной записи на чтение этого поля", username)
            return False
        return bool(int(str(raw)) & _UF_ACCOUNTDISABLE)
    except Exception as exc:  # noqa: BLE001
        log.warning("AD: не проверили признак отключения у %s (%s)", username, exc)
        return False
    finally:
        conn.unbind()


def apply_ad_fixes(ad: AdUser | None) -> AdUser | None:
    """Поправки к тому, что отдал каталог: отключённые записи, служебный домен почты
    и исключения по логину.

    Одно место на оба пути входа (по паролю и единый вход) — оба идут через
    lookup_ad_user. Роль из исключения ПЕРЕБИВАЕТ роль по группам: генеральный
    директор состоит в группе IT и по группам стал бы администратором.

    Отключённая в домене запись отсюда уходит как «не нашли» (None). При входе по паролю
    домен и так не пустил бы такого человека, а вот бесшовный переход с корпоративного
    портала пароль НЕ проверяет — без этой проверки уволенный сотрудник с ещё живой
    сессией на корпоративном портале продолжал бы заходить к нам."""
    if ad is None:
        return None
    if is_disabled_in_ad(ad.username):
        log.warning("AD: учётная запись %s отключена в домене — вход запрещён", ad.username)
        return None
    from dataclasses import replace
    over = ad_login_overrides().get(normalize_login(ad.username), {})
    email = over.get("email") or _strip_service_host(ad.email)
    role = over.get("role") or ad.role
    if (email, role) == (ad.email, ad.role):
        return ad
    return replace(ad, email=email, role=role)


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
        return apply_ad_fixes(lookup_user(normalize_login(username), config=cfg))
    except Exception as exc:  # noqa: BLE001
        if _is_connection_error(exc):
            log.error("AD: каталог недоступен при поиске %s (%s)", username, exc)
            raise AdUnavailable(str(exc)) from exc
        log.warning("AD: каталог недоступен при поиске %s (%s)", username, exc)
        return None


def ad_password_login(raw_login: str, password: str, client_addr: str = "") -> AdUser | None:
    """Полный путь входа по паролю: введённое значение → логин → пароль → данные.

    Сначала находим настоящий sAMAccountName и distinguishedName (форма принимает
    и почту, и логин — они не обязаны совпадать), только потом проверяем пароль
    (bind-ом по DN — работает при любом UPN-суффиксе). Любая неудача (логин не
    нашли / пароль неверный) — None: наружу должен уходить один и тот же честный
    отказ, не подсказывающий, какие учётные записи вообще существуют. Сбой связи
    с каталогом — отдельно, исключением AdUnavailable (см. вызывающий код в auth.py).

    Лимит попыток (защита доменных учёток от блокировки) проверяется ДО обращения
    к домену — при превышении домен вообще не трогаем. Считается по ПАРЕ «адрес
    обратившегося (client_addr) + логин» — иначе посторонний, который просто
    знает чужой рабочий адрес (это не секрет), мог бы закрыть человеку вход,
    посылая запросы с его логином со своего компьютера.
    """
    _check_rate_limit(raw_login, client_addr)
    found = find_login_with_dn(raw_login)
    if not found:
        _register_failed_attempt(raw_login, client_addr)
        return None
    login, dn = found
    if not check_password(login, password, dn=dn):
        _register_failed_attempt(raw_login, client_addr)
        return None
    _reset_rate_limit(raw_login, client_addr)
    return lookup_ad_user(login)


def resolve_ad_role(groups, config: Config | None = None) -> str | None:
    """Роль по группам AD либо None. Отдельной функцией — чтобы покрыть тестом."""
    return resolve_role(groups, config=config or sso_config())


def portal_role_for(ad: AdUser, db, full_name: str | None = None) -> str:
    """Роль в портале: группа AD → справочник 1С → «Сотрудник».

    full_name — ФИО, по которому ищем в справочнике. ad_get_or_create передаёт
    сюда ФИО, уже СВЕДЁННОЕ со справочником 1С (см. resolve_canonical_name в
    employees.py): короткая форма из каталога («Фамилия Имя» без отчества) в
    справочнике не находится, и человек-руководитель молча получал бы роль
    «Сотрудник». Без явного параметра (например, из check_ad.py) берём ФИО
    прямо из ad, как раньше."""
    role = ad.role if ad.role in GROUP_ROLES else resolve_ad_role(ad.groups)
    if role in GROUP_ROLES:
        return role
    from app.services.employees import find_employee
    emp = find_employee(db, full_name if full_name is not None else ad.full_name)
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

    ФИО: каталог часто отдаёт короткую форму («Фамилия Имя», без отчества).
    Отдел/руководитель/лимиты и роль «руководитель отдела» определяются по
    СПРАВОЧНИКУ 1С, где ФИО обычно полное. Поэтому СНАЧАЛА ищем каноническое
    (полное) ФИО в справочнике (resolve_canonical_name в employees.py: точное
    совпадение, иначе однозначный поиск по началу строки) — по ФИО из каталога,
    а если там не нашлось, то по прежнему ФИО учётной записи (оно могло уже
    быть каноническим). ТОЛЬКО этим итоговым ФИО пользуемся дальше — и для
    записи в учётную запись, и для подсчёта роли. Раньше роль считалась по ФИО
    из каталога ДО сверки со справочником, то есть по несверенному значению:
    новый руководитель отдела, чья учётка заводится первым входом, получал бы
    короткую форму ФИО, не находил себя в справочнике и молча оставался
    «Сотрудником» — с той же бедой, ради которой чинили прошлый раз (для уже
    существующих учёток), но на новой ветке (для только что заводимых).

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
    from app.services.employees import resolve_canonical_name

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

    # Каноническое ФИО (см. докстринг выше): сначала пробуем ФИО из каталога,
    # если не вышло — прежнее ФИО учётной записи (для новой учётки его нет).
    prev_name = user.full_name if user is not None else None
    canonical = None
    if ad.full_name:
        canonical = resolve_canonical_name(db, ad.full_name)
    if canonical is None and prev_name:
        canonical = resolve_canonical_name(db, prev_name)

    if canonical is not None:
        final_name = canonical
    else:
        final_name = ad.full_name or prev_name or key
        if ad.full_name:
            log.warning(
                "AD: сотрудник %r не найден в справочнике 1С (ни точным совпадением, "
                "ни однозначно по началу строки) — роль будет «Сотрудник», отдел не "
                "определится, письма согласования по отделу не придут",
                ad.full_name,
            )

    cfg = sso_config()
    role = portal_role_for(ad, db, full_name=final_name)

    if user is None:
        user = User(
            full_name=final_name, email=key, role=role,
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
        if final_name != user.full_name:
            user.full_name = final_name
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
