"""Нормы командировочных расходов: показать и сохранить (вкладка «Справочник → Лимиты»).

Читать может любой вошедший: те же суммы портал и так показывает каждому сотруднику
в окне сверки лимитов при создании заявки. Править — только тем, кого пускает
can_edit_limits (проверка на сервере, а не в браузере).
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import Employee, LimitRule, Setting, PER_DIEM_KEY, User
from app.schemas.schemas import LimitsIn
from app.services.audit import log_action
from app.integrations.taxi_yandex import TAXI_CLASSES
from app.services.limits import (AIR_RANK, RAIL_RANK, DEFAULT_PER_DIEM,
                                 can_edit_limits, per_diem)

router = APIRouter(prefix="/api/limits", tags=["Лимиты"])

# Категории, которые вообще можно править. Генерального директора здесь нет:
# его командировки не проверяются, и строки в базе у него не заводится.
EDITABLE_CATEGORIES = (Employee.CAT_MANAGEMENT, Employee.CAT_LEAD, Employee.CAT_STAFF)

# Человеческие названия полей — для записей в журнал
FIELD_TITLES = {
    "air_max": "класс авиабилета", "rail_max": "класс ж/д",
    "hotel_msk": "проживание Москва", "hotel_region": "проживание регионы",
    "spb_rail": "потолок ж/д Москва↔Петербург",
    "taxi_classes": "класс такси",
}


def _money(value) -> str:
    """1400 → «1 400», пусто → «не проверяется» (так это и подписано на экране)."""
    if value is None:
        return "не проверяется"
    return f"{value:,.0f}".replace(",", " ")


def _classes_ru(value: str | None) -> str:
    """«econom,comfort» → «эконом, комфорт»; пусто → «без ограничения».
    В журнале должно быть читаемо человеком, а не кодами партнёра."""
    names = [TAXI_CLASSES.get(c.strip(), c.strip())
             for c in (value or "").split(",") if c.strip()]
    return ", ".join(names) or "без ограничения"


@router.get("")
def get_limits(db: Session = Depends(get_db),
               user: User = Depends(get_current_user)) -> dict:
    """Нормы для экрана. Строк четыре: генеральный директор идёт первой, справочно."""
    rows = {r.category: r for r in db.scalars(select(LimitRule)).all()}
    per_row = db.get(Setting, PER_DIEM_KEY)

    rules = [{"category": Employee.CAT_GENDIR,
              "category_title": Employee.CATEGORY_TITLES[Employee.CAT_GENDIR],
              "checked": False, "air_max": None, "rail_max": None,
              "hotel_msk": None, "hotel_region": None, "spb_rail": None,
              "taxi_classes": None}]
    for category in EDITABLE_CATEGORIES:
        r = rows.get(category)
        if r is None:      # строку потеряли — на экране её просто не будет, молчать нельзя
            continue
        rules.append({"category": r.category,
                      "category_title": Employee.CATEGORY_TITLES.get(r.category, r.category),
                      "checked": True,
                      "air_max": r.air_max, "rail_max": r.rail_max,
                      "hotel_msk": r.hotel_msk, "hotel_region": r.hotel_region,
                      "spb_rail": r.spb_rail, "taxi_classes": r.taxi_classes})

    # «Последнее изменение» — самое свежее из обеих таблиц
    changed = [(r.updated_at, r.updated_by) for r in rows.values() if r.updated_at]
    if per_row is not None and per_row.updated_at:
        changed.append((per_row.updated_at, per_row.updated_by))
    last = max(changed, default=(None, None))

    return {
        "editable": can_edit_limits(db, user),
        "per_diem": per_diem(db),
        "updated_at": last[0], "updated_by": last[1],
        # Списки классов отдаём с сервера, чтобы выпадающие списки на экране и проверка
        # здесь не разошлись: впиши на экране слово, которого портал не знает, —
        # и проверка лимитов молча перестанет работать.
        "air_classes": list(AIR_RANK.keys()),
        "rail_classes": list(RAIL_RANK.keys()),
        "taxi_classes_all": [{"code": c, "title": t} for c, t in TAXI_CLASSES.items()],
        "rules": rules,
    }


@router.put("")
def save_limits(data: LimitsIn, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)) -> dict:
    """Сохраняет вкладку целиком. Пишет в журнал только то, что действительно изменилось."""
    if not can_edit_limits(db, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Менять лимиты может генеральный директор, администратор портала "
                            "или сотрудник, которому это право выдано отдельно.")

    if {r.category for r in data.rules} != set(EDITABLE_CATEGORIES):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Ожидаются ровно три категории: руководство, ведущий менеджер, "
                            "старший менеджер / прочие. Строка генерального директора "
                            "не редактируется — его командировки не проверяются.")

    # Сначала проверяем ВСЁ, потом сохраняем: наполовину сохранённые нормы хуже,
    # чем несохранённые — по ним уже посчитают заявку.
    for item in data.rules:
        if item.air_max.strip().lower() not in AIR_RANK:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Класс авиабилета «{item.air_max}» портал не знает. "
                                f"Допустимо: {', '.join(AIR_RANK)}.")
        if item.rail_max.strip().lower() not in RAIL_RANK:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Класс ж/д «{item.rail_max}» портал не знает. "
                                f"Допустимо: {', '.join(RAIL_RANK)}.")
        for code in [c.strip() for c in (item.taxi_classes or "").split(",") if c.strip()]:
            if code not in TAXI_CLASSES:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    f"Класс такси «{code}» портал не знает. "
                                    f"Допустимо: {', '.join(TAXI_CLASSES)}.")

    now = datetime.utcnow()
    changes: list[str] = []

    for item in data.rules:
        row = db.get(LimitRule, item.category)
        if row is None:            # строку потеряли — создаём заново, а не падаем
            row = LimitRule(category=item.category, air_max="эконом", rail_max="купе",
                            hotel_msk=0, hotel_region=0, spb_rail=None)
            db.add(row)
        title = Employee.CATEGORY_TITLES.get(item.category, item.category)
        for field in ("air_max", "rail_max", "hotel_msk", "hotel_region", "spb_rail",
                      "taxi_classes"):
            old = getattr(row, field)
            new = getattr(item, field)
            if field in ("air_max", "rail_max"):
                new = new.strip().lower()
            if field == "taxi_classes":
                new = ",".join(c.strip() for c in (new or "").split(",") if c.strip())
            if old == new:
                continue
            if field == "taxi_classes":
                shown_old, shown_new = _classes_ru(old), _classes_ru(new)
            elif field in ("air_max", "rail_max"):
                shown_old, shown_new = old, new
            else:
                shown_old, shown_new = _money(old), _money(new)
            changes.append(f"{title}, {FIELD_TITLES[field]}: {shown_old} → {shown_new}")
            setattr(row, field, new)
        # Отметка «кто последний трогал нормы» — одна на всё сохранение, поэтому
        # ставится и на соседние строки. Она отвечает на вопрос «кто менял лимиты»,
        # а не «какую именно строку»; подробности — в журнале.
        if changes:
            row.updated_at, row.updated_by = now, user.full_name

    per_row = db.get(Setting, PER_DIEM_KEY)
    if per_row is None:
        per_row = Setting(key=PER_DIEM_KEY, value=str(DEFAULT_PER_DIEM))
        db.add(per_row)
    if per_row.value != str(data.per_diem):
        was = _money(int(per_row.value)) if per_row.value.isdigit() else per_row.value
        changes.append(f"суточные по РФ: {was} → {_money(data.per_diem)}")
        per_row.value = str(data.per_diem)
        per_row.updated_at, per_row.updated_by = now, user.full_name

    for text in changes:
        log_action(db, "Изменены лимиты", text, None, user)
    db.commit()
    return {"saved": len(changes), "changes": changes}
