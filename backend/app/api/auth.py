"""Вход в систему. Самостоятельной регистрации НЕТ (решение от 2026-07-08):
пользователей заводят централизованно (в будущем — через Active Directory, Фаза 5;
сейчас — автоматически при старте сервера, см. services/seed.py)."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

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


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_out(user)
