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

    # Обычный вход по локальному паролю (штатные учётки работают как раньше).
    # Вход через AD раньше был здесь же — самописный модуль удалён,
    # его заменит библиотека mfo-sso на следующем шаге работы.
    if user is not None and verify_password(data.password, user.password_hash):
        if not user.is_active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Учётная запись отключена")
        return TokenOut(access_token=create_token(user), user=_user_out(user))

    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверная почта или пароль")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_out(user)
