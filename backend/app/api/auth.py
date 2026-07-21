"""Вход в систему. Самостоятельной регистрации НЕТ (решение от 2026-07-08):
пользователей заводят централизованно (в будущем — через Active Directory, Фаза 5;
сейчас — автоматически при старте сервера, см. services/seed.py)."""
from fastapi import APIRouter, Depends, HTTPException, status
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
    email = data.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))

    # 1) Обычный вход по локальному паролю (штатные учётки работают как раньше)
    if user is not None and verify_password(data.password, user.password_hash):
        if not user.is_active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Учётная запись отключена")
        return TokenOut(access_token=create_token(user), user=_user_out(user))

    # 2) Вход через Active Directory (если включён): пароль проверяет домен Windows.
    #    Роль у новой учётки — «Сотрудник»; у существующей роль сохраняется.
    from app.integrations.active_directory import ad_authenticate
    ad = ad_authenticate(email, data.password)
    if ad is not None:
        if user is None:
            from app.core.security import hash_password
            import secrets
            user = User(
                full_name=ad["full_name"], email=email, role=Role.EMPLOYEE,
                # локальный пароль недоступен для входа — вход только через AD
                password_hash=hash_password(secrets.token_urlsafe(24)),
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        if not user.is_active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Учётная запись отключена")
        return TokenOut(access_token=create_token(user), user=_user_out(user))

    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверная почта или пароль")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_out(user)
