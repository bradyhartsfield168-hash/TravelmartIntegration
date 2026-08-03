"""Журнал по всей системе (модуль 15) — только для роли «Администратор».

Ограничение не для красоты: общий журнал показывает чужие заявки и адреса,
то есть обходит разграничение видимости из модуля 2. Поэтому доступ к нему
уже, чем «всем участникам согласования».
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.config import settings as cfg
from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import AuditLog, Notification, Request, Stage, User, Role, Setting
from app.schemas.schemas import RoleIn, SettingsIn
from app.services import appsettings
from app.services.audit import log_action
from app.services.backup import _latest_backup_age_hours
from app.services.employees import find_employee
from app.integrations.onec_zup import ping_1c

router = APIRouter(prefix="/api/admin", tags=["Администрирование"])


def _require_admin(user: User) -> None:
    if user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Раздел «Администрирование» доступен только администратору портала.")


@router.get("/audit")
def system_audit(limit: int = 200, offset: int = 0, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)) -> dict:
    """Действия по всей системе, свежие сверху."""
    _require_admin(user)
    limit = max(1, min(limit, 500))
    total = db.scalar(select(func.count(AuditLog.id))) or 0
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc())
                      .limit(limit).offset(max(0, offset))).all()
    return {"total": total, "rows": [
        {"id": r.id, "request_id": r.request_id, "user_name": r.user_name,
         "action": r.action, "details": r.details, "created_at": r.created_at}
        for r in rows]}


@router.get("/notifications")
def system_notifications(limit: int = 200, offset: int = 0, db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)) -> dict:
    """Письма по всей системе, свежие сверху."""
    _require_admin(user)
    limit = max(1, min(limit, 500))
    total = db.scalar(select(func.count(Notification.id))) or 0
    rows = db.scalars(select(Notification).order_by(Notification.id.desc())
                      .limit(limit).offset(max(0, offset))).all()
    return {"total": total, "rows": [
        {"id": r.id, "request_id": r.request_id, "to_email": r.to_email,
         "subject": r.subject, "send_status": r.send_status, "created_at": r.created_at}
        for r in rows]}


@router.get("/users")
def list_users(db: Session = Depends(get_db),
               user: User = Depends(get_current_user)) -> dict:
    """Учётные записи портала для экрана «Люди»."""
    _require_admin(user)
    rows = db.scalars(select(User).order_by(User.full_name)).all()
    return {
        # Список ролей отдаём с сервера, чтобы выпадающий список на экране и проверка
        # здесь не разошлись.
        "roles": [{"value": r, "label": Role.TITLES.get(r, r)} for r in Role.ALL],
        "rows": [{
            "id": u.id, "full_name": u.full_name, "email": u.email,
            "role": u.role, "role_title": Role.TITLES.get(u.role, u.role),
            "is_active": u.is_active,
            "last_login_at": u.last_login_at,
            # Нашлась ли карточка в справочнике 1С. Без неё портал не знает ни отдела,
            # ни категории лимитов — то есть человек не сможет ни согласовать, ни
            # получить проверку лимитов. Показываем это администратору сразу.
            "in_directory": find_employee(db, u.full_name) is not None,
        } for u in rows],
    }


@router.put("/users/{user_id}/role")
def change_role(user_id: int, data: RoleIn, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)) -> dict:
    """Меняет роль учётной записи. Пишет в журнал только настоящее изменение."""
    _require_admin(user)

    if data.role not in Role.ALL:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Неизвестная роль «{data.role}». Допустимо: "
                            + ", ".join(Role.TITLES[r] for r in Role.ALL))

    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Такой учётной записи нет.")

    if target.role == data.role:
        return {"changed": False}

    # Снять с себя последнюю роль администратора — значит запереть раздел от всех:
    # вернуть право можно будет только правкой базы руками.
    if (target.id == user.id and target.role == Role.ADMIN
            and db.scalar(select(func.count(User.id)).where(User.role == Role.ADMIN)) == 1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Вы единственный администратор портала — снять с себя эту роль "
                            "нельзя, иначе раздел «Администрирование» станет недоступен всем. "
                            "Сначала назначьте администратором кого-то ещё.")

    was = Role.TITLES.get(target.role, target.role)
    became = Role.TITLES.get(data.role, data.role)
    target.role = data.role
    log_action(db, "Изменена роль", f"{target.full_name}: {was} → {became}", None, user)
    db.commit()
    return {"changed": True}


# Выключатели, которые панель ПОКАЗЫВАЕТ, но менять не даёт. Причины разные, обе
# честные: домен и переход с корпоративного портала одним щелчком запирают в портале
# всех, включая администратора; фоновые опросы поднимаются один раз при старте, и
# переключатель создавал бы ложное впечатление, что изменение подействовало.
READONLY_FLAGS = [
    ("AD_LOGIN_ENABLED", "Вход через домен",
     "Меняется в файле .env — неверное включение запирает вход всем."),
    ("PROXY_SSO_ENABLED", "Вход без пароля через привратник",
     "Меняется в файле .env — неверное включение запирает вход всем."),
    ("ONEC_ENABLED", "Создание командировки в 1С:ЗУП", "Меняется в файле .env."),
    ("MAIL_IMAP_ENABLED", "Чтение почты (билеты)",
     "Меняется в файле .env: фоновое чтение запускается при старте портала."),
    ("PORTAL_HANDOFF_SECRET", "Переход с корпоративного портала",
     "Меняется в файле .env вместе с PORTAL_HANDOFF_AUDIENCE — портал не стартует, "
     "если задано только одно."),
    ("CORTEOS_ENABLED", "Обмен с Демлинком",
     "Меняется в файле .env: фоновый опрос запускается при старте портала."),
    ("BACKUP_ENABLED", "Резервное копирование базы",
     "Меняется в файле .env: копирование запускается при старте портала."),
]


@router.get("/settings")
def get_settings(db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)) -> dict:
    """Настройки для экрана: редактируемые — со значениями, прочие — справочно."""
    _require_admin(user)

    editable = []
    for field in appsettings.EDITABLE:
        row = db.get(Setting, field.key)
        editable.append({
            "key": field.key, "title": field.title, "kind": field.kind, "hint": field.hint,
            "value": appsettings.get_str(db, field.key),
            # from_env=True — значение берётся из файла, строки в базе нет. На экране это
            # подписано «из файла», а кнопка «Сбросить» для такой настройки не нужна.
            "from_env": row is None,
            "env_value": appsettings.env_value(field.key),
            "updated_at": row.updated_at if row else None,
            "updated_by": row.updated_by if row else None,
        })

    return {
        "editable": editable,
        "readonly": [{"key": key, "title": title, "hint": hint,
                      "enabled": bool(getattr(cfg, key, False))}
                     for key, title, hint in READONLY_FLAGS],
    }


@router.put("/settings")
def save_settings(data: SettingsIn, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)) -> dict:
    """Сохраняет настройки. value=None — сброс к значению из файла .env.

    Сначала проверяем ВСЁ, потом сохраняем: наполовину применённые настройки хуже,
    чем неприменённые — по ним уже уйдут письма.
    """
    _require_admin(user)

    prepared = []
    for item in data.items:
        if item.key not in appsettings.BY_KEY:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Настройка «{item.key}» не меняется через портал — "
                                "только в файле .env.")
        if item.value is None:
            prepared.append((item.key, None))
            continue
        try:
            prepared.append((item.key, appsettings.validate(item.key, item.value)))
        except ValueError as exc:
            title = appsettings.BY_KEY[item.key].title
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"«{title}»: {exc}")

    now = datetime.utcnow()
    changes: list[str] = []

    for key, value in prepared:
        title = appsettings.BY_KEY[key].title
        was = appsettings.get_str(db, key)
        row = db.get(Setting, key)

        if value is None:                      # сброс к файлу
            if row is None:
                continue
            db.delete(row)
            became = appsettings.env_value(key)
            if was != became:
                changes.append(f"{title}: {was or 'пусто'} → {became or 'пусто'} (из файла)")
            continue

        if was == value and row is not None:
            continue
        if row is None:
            row = Setting(key=key, value=value)
            db.add(row)
        else:
            row.value = value
        row.updated_at, row.updated_by = now, user.full_name
        if was != value:
            changes.append(f"{title}: {was or 'пусто'} → {value or 'пусто'}")

    for text in changes:
        log_action(db, "Изменена настройка", text, None, user)
    db.commit()
    return {"saved": len(changes), "changes": changes}


@router.get("/health")
def health(db: Session = Depends(get_db),
           user: User = Depends(get_current_user)) -> dict:
    """Состояние системы. Считается ТОЛЬКО по своей базе — наружу никто не ходит,
    иначе страница висла бы вместе с чужим сервером."""
    _require_admin(user)

    day_ago = datetime.utcnow() - timedelta(days=1)
    fresh = select(func.count(Notification.id)).where(Notification.created_at >= day_ago)
    total = db.scalar(fresh) or 0
    # «Не получилось» — это и ошибка отправки, и «слать некуда». Запланированные
    # при выключенной рассылке письма ошибкой НЕ считаем: это ожидаемое поведение.
    failed = db.scalar(fresh.where(
        Notification.send_status.like("ошибка%")
        | Notification.send_status.like("не отправлено%"))) or 0

    age = _latest_backup_age_hours()

    stage_rows = db.execute(
        select(Request.stage, func.count(Request.id)).group_by(Request.stage)).all()
    counts = {stage: count for stage, count in stage_rows}

    return {
        "email": {
            "enabled": appsettings.get_bool(db, "EMAIL_ENABLED"),
            "test_redirect": appsettings.get_str(db, "NOTIFY_TEST_REDIRECT"),
            "last_day_total": total,
            "last_day_failed": failed,
        },
        "integrations": [
            {"key": "onec", "title": "1С:ЗУП", "enabled": cfg.ONEC_ENABLED,
             "target": cfg.ONEC_BASE_URL},
            {"key": "ad", "title": "Вход через домен", "enabled": cfg.AD_LOGIN_ENABLED,
             "target": cfg.LDAP_URL},
            {"key": "corteos", "title": "Обмен с Демлинком", "enabled": cfg.CORTEOS_ENABLED,
             "target": cfg.CORTEOS_PORTAL_URL or "адрес кабинета не задан"},
            {"key": "mail_imap", "title": "Чтение почты (билеты)",
             "enabled": cfg.MAIL_IMAP_ENABLED,
             "target": f"{cfg.MAIL_IMAP_USER} на {cfg.MAIL_IMAP_HOST}:{cfg.MAIL_IMAP_PORT}"},
        ],
        "backup": {
            "enabled": cfg.BACKUP_ENABLED,
            "age_hours": round(age, 1) if age is not None else None,
            "interval_hours": cfg.BACKUP_INTERVAL_HOURS,
        },
        "stages": [{"stage": s, "title": Stage.TITLES.get(s, s), "count": counts.get(s, 0)}
                   for s in Stage.ORDER],
    }


@router.post("/check-1c")
def check_1c(user: User = Depends(get_current_user)) -> dict:
    """Живая проверка связи с 1С — только по кнопке."""
    _require_admin(user)
    return ping_1c()
