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


def check_password(username: str, password: str) -> bool:
    """Проверка доменного пароля: вход в каталог от имени самого человека."""
    username = normalize_login(username)
    cfg = sso_config()
    if not username or not password or not cfg.ldap_configured:
        return False
    suffix = cfg.upn_suffix
    upn = f"{username}@{suffix}" if suffix else username
    try:
        from ldap3 import Connection, NONE, Server
        server = Server(cfg.ldap_url, get_info=NONE, connect_timeout=5)
        conn = Connection(server, user=upn, password=password, auto_bind=True, receive_timeout=10)
        conn.unbind()
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("AD: пароль не подошёл для %s (%s)", username, exc)
        return False


def lookup_ad_user(username: str) -> AdUser | None:
    """Личность и группы из каталога (сервисной учёткой), без запрета по группам."""
    return lookup_user(normalize_login(username), config=sso_config())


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

    Роль пересчитывается на каждом входе — убрали из группы AD, права уходят.
    Исключение: роль «Администратор», выданную вручную (set_role.py), вход не
    понижает — иначе администратор портала, которого нет в группе AD, потерял бы
    доступ к журналу при первом же входе.
    """
    import secrets
    from sqlalchemy import select
    from app.core.security import hash_password
    from app.models.models import User

    key = email_key(ad)
    user = db.scalar(select(User).where(User.email == key))
    role = portal_role_for(ad, db)
    if user is None:
        user = User(
            full_name=ad.full_name or key, email=key, role=role,
            # локального пароля нет: вход только через домен
            password_hash=hash_password(secrets.token_urlsafe(24)),
        )
        db.add(user)
    else:
        if ad.full_name:
            user.full_name = ad.full_name
        if user.role != Role.ADMIN:
            user.role = role
    db.flush()
    return user
