"""Вход в систему. Самостоятельной регистрации НЕТ (решение от 2026-07-08):
пользователей заводят централизованно (в будущем — через Active Directory, Фаза 5;
сейчас — автоматически при старте сервера, см. services/seed.py)."""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import verify_password, create_token, get_current_user
from app.models.db import get_db
from app.models.models import User, Role
from app.schemas.schemas import LoginIn, TokenOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["Вход"])


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id, full_name=user.full_name, email=user.email,
        role=user.role, role_title=Role.TITLES.get(user.role, user.role),
    )


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, db: Session = Depends(get_db)):
    """Вход. При AD_LOGIN_ENABLED=true — только через домен, локальные пароли не действуют."""
    from app.core.config import settings

    if settings.AD_LOGIN_ENABLED:
        from app.services.ad_login import ad_get_or_create, check_password, lookup_ad_user
        login_name = data.email  # можно вводить и доменный логин, и рабочую почту
        if not check_password(login_name, data.password):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный логин или пароль домена")
        ad = lookup_ad_user(login_name)
        if ad is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "Учётная запись не найдена в каталоге домена. Обратитесь в IT.")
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
    from app.services.ad_login import ad_get_or_create, lookup_ad_user, sso_config

    try:
        verify_gateway_secret(request.headers.get("X-Auth-Gateway", ""), config=sso_config())
    except SsoError as exc:
        raise HTTPException(exc.status_code, exc.detail)

    username = normalize_remote_user(request.headers.get("X-Remote-User", ""))
    if not username:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "no_remote_user")
    ad = lookup_ad_user(username)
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
