"""Вход через Active Directory (корпоративный каталог Windows, домен mfo.local).

Как работает (простыми словами): когда человек вводит почту и пароль, портал
сначала проверяет свою базу. Если пароль не подошёл или пользователя нет —
спрашивает у домена Windows: «этот логин/пароль настоящий?» (операция bind по
протоколу LDAP). Если домен подтвердил — пускаем и заводим учётку автоматически.

Что нужно от IT, чтобы включить:
  - адрес контроллера домена (обычно просто ldap://mfo.local) → AD_SERVER в .env;
  - сетевой доступ с нашего сервера на порт 389 (LDAP) или 636 (LDAPS).
  Сервисная учётка НЕ обязательна: мы проверяем пароль самого входящего.

Включение: AD_ENABLED=true в backend/.env. Библиотека ldap3 (в requirements.txt).
Роль новичкам — «Сотрудник»; роли участников согласования назначаются как раньше
(вручную), чтобы никто из домена случайно не получил лишних прав.
"""
from app.core.config import settings


def ad_authenticate(email: str, password: str) -> dict | None:
    """Проверяет логин/пароль в Active Directory.

    Возвращает {"email", "full_name"} при успехе, None — при неверном пароле,
    выключенном AD или недоступном сервере (вход тогда просто не пускает через AD,
    ничего не ломая).
    """
    if not settings.AD_ENABLED or not password:
        return None  # пустой пароль нельзя: LDAP счёл бы это «анонимным» входом

    try:
        import ldap3
    except ImportError:
        return None  # библиотека не установлена — AD тихо выключен

    email = email.strip().lower()
    # Логин для домена: сама почта (UPN), а если домен почты другой —
    # ещё и вариант «имя_из_почты@домен_AD».
    logins = [email]
    local_part = email.split("@")[0]
    if settings.AD_DOMAIN and not email.endswith("@" + settings.AD_DOMAIN.lower()):
        logins.append(f"{local_part}@{settings.AD_DOMAIN}")

    try:
        server = ldap3.Server(settings.AD_SERVER, connect_timeout=settings.AD_TIMEOUT)
        for login in logins:
            try:
                conn = ldap3.Connection(server, user=login, password=password,
                                        authentication=ldap3.SIMPLE,
                                        receive_timeout=settings.AD_TIMEOUT)
                if not conn.bind():
                    continue  # пароль не подошёл под этот вариант логина
            except Exception:
                continue
            # Пароль подтверждён. Попробуем узнать ФИО (не критично, если не выйдет).
            full_name = ""
            try:
                base_dn = ",".join(f"DC={p}" for p in settings.AD_DOMAIN.split(".") if p)
                conn.search(base_dn,
                            f"(|(userPrincipalName={login})(mail={email}))",
                            attributes=["displayName", "mail"])
                if conn.entries:
                    full_name = str(conn.entries[0].displayName or "")
            except Exception:
                pass
            conn.unbind()
            return {"email": email, "full_name": full_name or local_part}
    except Exception:
        return None  # сервер AD недоступен — вход через AD просто не сработает
    return None
