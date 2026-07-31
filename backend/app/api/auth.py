"""Вход в систему. Самостоятельной регистрации НЕТ (решение от 2026-07-08):
пользователей заводят централизованно (в будущем — через Active Directory, Фаза 5;
сейчас — автоматически при старте сервера, см. services/seed.py)."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import verify_password, create_token, get_current_user
from app.models.db import get_db
from app.models.models import User, Role
from app.schemas.schemas import LoginIn, TokenOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["Вход"])
log = logging.getLogger("portal.ad")

# Машинные коды ошибок из библиотеки mfo-sso → русский текст пользователю.
# Код остаётся в журнале (по нему ищут причину), наружу уходит понятный текст.
_SSO_ERROR_TEXT = {
    "sso_disabled": "Единый вход через шлюз выключен",
    "gateway_untrusted": "Шлюз единого входа не подтверждён",
}


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id, full_name=user.full_name, email=user.email,
        role=user.role, role_title=Role.TITLES.get(user.role, user.role),
    )


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    """Вход. При AD_LOGIN_ENABLED=true — только через домен, локальные пароли не действуют."""
    from app.core.config import settings

    if settings.AD_LOGIN_ENABLED:
        from app.services.ad_login import AdUnavailable, TooManyAttempts, ad_get_or_create, ad_password_login

        # Выключатель включён «в пустоту»: без сервисной учётки локальные пароли уже
        # не действуют (мы ниже), а доменные ещё не могут заработать — портал ответил
        # бы всем «неверный логин или пароль». Честный отказ вместо этого.
        if not settings.LDAP_BIND_USER or not settings.LDAP_BIND_PASSWORD:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                "Вход через домен включён, но не настроен: обратитесь к администратору.")

        login_name = data.email  # можно вводить и доменный логин, и рабочую почту
        # Адрес обратившегося — для лимита неудачных попыток (см. ad_login.py):
        # считаем по паре «адрес + логин», а не по одному логину, иначе кто угодно,
        # зная чужой рабочий адрес, мог бы закрыть человеку вход с ЕГО компьютера.
        client_addr = request.client.host if request.client else ""
        # ad_password_login сам находит настоящий логин по введённому значению
        # (почта в форме может не совпадать с логином в каталоге), проверяет
        # пароль и читает данные. Любая причина неудачи — один и тот же честный
        # отказ, чтобы не подсказывать, какие учётные записи вообще существуют.
        try:
            ad = ad_password_login(login_name, data.password, client_addr=client_addr)
        except TooManyAttempts:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                "Слишком много неудачных попыток, подождите несколько минут")
        except AdUnavailable:
            log.warning("AD: каталог недоступен при входе по паролю (%s)", login_name)
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                "Каталог домена сейчас недоступен, попробуйте позже или обратитесь в IT.")
        except Exception:  # noqa: BLE001 — неожиданный сбой не должен выглядеть как 500
            log.exception("AD: сбой при входе по паролю")
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                "Каталог домена сейчас недоступен, попробуйте позже или обратитесь в IT.")
        if ad is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный логин или пароль")
        user = ad_get_or_create(db, ad)
        if not user.is_active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Учётная запись отключена")
        db.commit(); db.refresh(user)
        return TokenOut(access_token=create_token(user), user=_user_out(user))

    # Вход не через домен работает, пока AD не включён (переходный период).
    email = data.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверная почта или пароль")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Учётная запись отключена")
    return TokenOut(access_token=create_token(user), user=_user_out(user))


@router.post("/sso", response_model=TokenOut)
def sso_login(request: Request, db: Session = Depends(get_db)):
    """Единый вход: личность подтвердил привратник (Apache с ключом домена).

    Включается PROXY_SSO_ENABLED, когда IT поставят привратник перед порталом.
    Заголовкам верим только при совпадении общего секрета.
    """
    from mfo_sso import SsoError, normalize_remote_user, verify_gateway_secret
    from app.services.ad_login import AdUnavailable, ad_get_or_create, lookup_ad_user, sso_config

    try:
        verify_gateway_secret(request.headers.get("X-Auth-Gateway", ""), config=sso_config())
    except SsoError as exc:
        log.info("SSO отказ: %s", exc.detail)  # код — в журнал, тексту наружу — по-русски
        raise HTTPException(exc.status_code, _SSO_ERROR_TEXT.get(exc.detail, "Единый вход недоступен"))

    username = normalize_remote_user(request.headers.get("X-Remote-User", ""))
    if not username:
        log.info("SSO отказ: no_remote_user")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Шлюз не передал пользователя")
    try:
        ad = lookup_ad_user(username)
    except AdUnavailable:
        log.warning("AD: каталог недоступен при едином входе (%s)", username)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Каталог домена сейчас недоступен, попробуйте позже или обратитесь в IT.")
    except Exception:  # noqa: BLE001 — неожиданный сбой не должен выглядеть как 500
        log.exception("AD: сбой при едином входе")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Каталог домена сейчас недоступен, попробуйте позже или обратитесь в IT.")
    if ad is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Учётная запись не найдена в каталоге домена. Обратитесь в IT.")
    user = ad_get_or_create(db, ad)
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Учётная запись отключена")
    db.commit(); db.refresh(user)
    return TokenOut(access_token=create_token(user), user=_user_out(user))


def _subnet_allowed(client_ip: str) -> bool:
    """Разрешена ли сеть, из которой пришёл переход. Пустая настройка = не ограничиваем."""
    import ipaddress

    raw = (settings.HANDOFF_ALLOWED_SUBNETS or "").strip()
    if not raw:
        return True
    try:
        addr = ipaddress.ip_address(client_ip)
    except ValueError:
        log.warning("Переход отклонён: адрес %r не распознан как IP", client_ip)
        return False
    # Двойной стек IPv4/IPv6 иногда отдаёт IPv4-адрес обёрнутым в IPv6
    # (::ffff:192.168.1.50) — разворачиваем его. Без этого HANDOFF_ALLOWED_SUBNETS,
    # записанный обычным IPv4 CIDR (как сейчас), не совпал бы ни с одним таким адресом,
    # и вход отвалился бы у всех разом, если сервер когда-нибудь поднимут на IPv6.
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            if addr in ipaddress.ip_network(item, strict=False):
                return True
        except ValueError:
            log.warning("HANDOFF_ALLOWED_SUBNETS: не разобрана сеть %r", item)
    return False


def _peek_username(token: str) -> str:
    """Логин из билета — ТОЛЬКО для журнала при отказе, без проверки подписи (билет мог
    её не пройти). Кто именно прислал плохой билет — полезно знать, чтобы отследить серию
    попыток переигровки/подбора; на решение «пускать/не пускать» это никак не влияет.

    Билет НЕ проверен — значение может быть чем угодно: перевод строки, управляющие
    символы, тысячи байт. Обрезаем длину (120 — тот же предел, что библиотека применяет
    к ПРОВЕРЕННОМУ логину, см. _MAX_USERNAME_LEN в mfo_sso/handoff.py) и полагаемся на то,
    что вызывающий код печатает результат через %r (не %s) — repr() экранирует переводы
    строк и управляющие символы. Без этого один билет с "\\n" в логине мог бы вписать в
    журнал вторую, полностью выдуманную строку."""
    import base64
    import json

    try:
        encoded = (token or "").split(".", 1)[0]
        pad = "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded + pad))
        value = str(payload.get("u", "?"))
    except Exception:  # noqa: BLE001 — это диагностика, а не проверка; любой сбой = "?"
        return "?"
    return value[:120]


@router.get("/handoff")
def handoff_login(token: str, request: Request, db: Session = Depends(get_db)):
    """Бесшовный переход с корпоративного портала: он подписал одноразовый билет.

    Билет несёт только «кто» и «как вошёл» — роль считаем сами, как при доменном входе.
    Иначе взлом корпоративного портала означал бы администратора во всех сервисах.
    """
    from mfo_sso import HandoffError, verify_handoff_token
    from app.services.ad_login import AdUnavailable, ad_get_or_create, lookup_ad_user
    from app.services.handoff_store import DbSeenStore
    from app.services.audit import log_action

    # Сюда приходят прямым переходом браузера (не запросом из нашего интерфейса) —
    # обычный HTTPException показал бы голый машинный JSON, для генерального директора
    # это единственная дверь входа. Поэтому любой отказ уводит на страницу входа с
    # ПОМЕТКОЙ (не текстом!) об ошибке — свою фразу LoginPage покажет сам, по факту
    # пометки, а не по содержимому адреса; так адрес не становится переносчиком чужого
    # текста на нашу страницу. Что именно не так с билетом — как и раньше, только в
    # журнал сервера (это подсказка тому, кто подбирает билет, наружу её не отдаём).
    def fail() -> RedirectResponse:
        return RedirectResponse("/#handoff_error=1", status_code=status.HTTP_303_SEE_OTHER)

    if not settings.PORTAL_HANDOFF_SECRET or not settings.PORTAL_HANDOFF_AUDIENCE:
        log.warning("Переход отклонён: приём не настроен (нет секрета/имени сервиса)")
        return fail()

    # Гейт подсети — ДО проверки билета: даже верный билет не должен работать
    # из произвольной сети.
    client_ip = request.client.host if request.client else ""
    if not _subnet_allowed(client_ip):
        log.warning("Переход отклонён: адрес %s вне разрешённых сетей", client_ip)
        return fail()

    allowed_via = tuple(v.strip() for v in settings.HANDOFF_ALLOWED_VIA.split(",") if v.strip())
    try:
        subject = verify_handoff_token(
            token,
            audience=settings.PORTAL_HANDOFF_AUDIENCE,
            secret=settings.PORTAL_HANDOFF_SECRET,
            seen=DbSeenStore(db),
            allowed_via=allowed_via or ("ldap",),
        )
    except HandoffError as exc:
        # Код — в журнал вместе с логином (лучшая попытка, билет мог не пройти проверку)
        # и адресом: без этого серию попыток переигровки/подбора потом не отследить.
        # %r у логина (не %s!): значение из непроверенного билета, repr() экранирует
        # переводы строк и управляющие символы — иначе можно вписать в журнал вторую,
        # поддельную строку. Адрес трогать так не нужно — он из соединения, достоверный.
        log.warning("Переход отклонён (%s): логин=%r, адрес=%s",
                    exc.detail, _peek_username(token), client_ip)
        return fail()

    # Отдельные except (не единый except (AdUnavailable, Exception)): недоступность
    # каталога — ожидаемая причина (log.warning, без трассировки), а неожиданный сбой
    # библиотеки/сети — log.exception со стектрейсом, чтобы его можно было найти и
    # починить. Ровно то же разделение, что в sso_login.
    try:
        ad = lookup_ad_user(subject.username)
    except AdUnavailable:
        log.warning("AD: каталог недоступен при переходе (%s)", subject.username)
        return fail()
    except Exception:  # noqa: BLE001 — неожиданный сбой не должен выглядеть как 500
        log.exception("AD: сбой при переходе (%s)", subject.username)
        return fail()
    if ad is None:
        log.warning("Переход отклонён: учётная запись %s не найдена в каталоге домена", subject.username)
        return fail()

    user = ad_get_or_create(db, ad)
    if not user.is_active:
        log.warning("Переход отклонён: учётная запись %s отключена", user.email)
        return fail()
    # Вход без ввода пароля должен быть виден в журнале.
    log_action(db, "Вход с корпоративного портала",
               f"{subject.username}, способ: {subject.via}, адрес: {client_ip}", None, user)
    db.commit(); db.refresh(user)

    # Сессию отдаём через «решётку» в адресе: она не уходит на сервер и не оседает
    # в журналах веб-сервера, в отличие от обычных параметров ссылки.
    return RedirectResponse(f"/#token={create_token(user)}",
                            status_code=status.HTTP_303_SEE_OTHER)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_out(user)
