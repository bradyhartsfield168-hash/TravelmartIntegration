# -*- coding: utf-8 -*-
"""Тесты раздела «Администрирование»: слой настроек, переезд чтения, роли,
последний вход, состояние системы, права. Запуск: python test_admin_panel.py"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  — поднимает базу и заполняет справочники
from app.models.db import SessionLocal
from app.models.models import Setting, User, Role

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()

def drop(key):
    """Убрать строку настройки из базы — значит вернуться к значению из .env."""
    row = db.get(Setting, key)
    if row is not None:
        db.delete(row); db.commit()

def put(key, value):
    row = db.get(Setting, key)
    if row is None:
        row = Setting(key=key, value=value); db.add(row)
    else:
        row.value = value
    db.commit()

print("\n--- 1. Настройка: база поверх .env ---")
from app.core.config import settings as cfg
from app.services import appsettings

drop("TITUL_EMAIL")
check("нет строки в базе — берётся значение из .env",
      appsettings.get_str(db, "TITUL_EMAIL") == cfg.TITUL_EMAIL,
      extra=appsettings.get_str(db, "TITUL_EMAIL"))
put("TITUL_EMAIL", "buh@example.com")
check("строка в базе перекрывает .env",
      appsettings.get_str(db, "TITUL_EMAIL") == "buh@example.com")
drop("TITUL_EMAIL")
check("строку удалили — снова значение из .env",
      appsettings.get_str(db, "TITUL_EMAIL") == cfg.TITUL_EMAIL)

drop("EMAIL_ENABLED")
check("выключатель без строки в базе = значение из .env",
      appsettings.get_bool(db, "EMAIL_ENABLED") == cfg.EMAIL_ENABLED)
put("EMAIL_ENABLED", "true")
check("«true» в базе читается как включено", appsettings.get_bool(db, "EMAIL_ENABLED") is True)
put("EMAIL_ENABLED", "false")
check("«false» в базе читается как выключено", appsettings.get_bool(db, "EMAIL_ENABLED") is False)
drop("EMAIL_ENABLED")

check("значение выключателя из .env читается строкой «true»/«false» (не Python «True»/«False»)",
      appsettings.env_value("EMAIL_ENABLED") == ("true" if cfg.EMAIL_ENABLED else "false"),
      extra=appsettings.env_value("EMAIL_ENABLED"))

print("\n--- 2. Проверка значений ---")
def bad(key, raw):
    try:
        appsettings.validate(key, raw); return False
    except ValueError:
        return True

check("ключ вне белого списка не принимается", bad("SECRET_KEY", "что-нибудь"))
check("адрес портала без http:// отклонён", bad("APP_BASE_URL", "portal.mfo.local"))
check("адрес портала с http:// принят и без хвостовой косой черты",
      appsettings.validate("APP_BASE_URL", "http://portal.mfo.local/") == "http://portal.mfo.local")
check("почта без собаки отклонена", bad("TITUL_EMAIL", "titul_205"))
check("тестовый получатель может быть пустым",
      appsettings.validate("NOTIFY_TEST_REDIRECT", "  ") == "")
check("список почт приводится к единому виду",
      appsettings.validate("LIMITS_EDITORS", " a@b.ru ; c@d.ru ") == "a@b.ru, c@d.ru",
      extra=appsettings.validate("LIMITS_EDITORS", " a@b.ru ; c@d.ru "))
check("в списке почт мусор отклонён", bad("LIMITS_EDITORS", "a@b.ru, вася"))
check("выключатель приводится к «true»/«false»",
      appsettings.validate("EMAIL_ENABLED", "да") == "true"
      and appsettings.validate("EMAIL_ENABLED", "нет") == "false")

print("\n--- 3. Переключатель из базы реально влияет на поведение ---")
from app.models.models import Notification
from app.services.notify import plan_email, link_to_request
from app.services.limits import can_edit_limits

put("EMAIL_ENABLED", "false")
plan_email(db, None, "someone@medfarmu.ru", "Проверка выключателя", "тело письма")
db.commit()
last = db.query(Notification).order_by(Notification.id.desc()).first()
check("при выключенной рассылке письмо только записано в журнал",
      "выключена" in (last.send_status or ""), extra=last.send_status)
db.delete(last); db.commit()
drop("EMAIL_ENABLED")

put("NOTIFY_TEST_REDIRECT", "test.box@medfarmu.ru")
put("EMAIL_ENABLED", "false")
plan_email(db, None, "real.person@medfarmu.ru", "Проверка перенаправителя", "тело письма")
db.commit()
last = db.query(Notification).order_by(Notification.id.desc()).first()
check("тестовый перенаправитель из базы подхвачен",
      "test.box@medfarmu.ru" in last.to_email and "real.person@medfarmu.ru" in last.to_email,
      extra=last.to_email)
db.delete(last); db.commit()
drop("NOTIFY_TEST_REDIRECT"); drop("EMAIL_ENABLED")

put("APP_BASE_URL", "http://portal.mfo.local")
check("ссылка в письме строится по адресу из базы",
      link_to_request(db, 42) == "http://portal.mfo.local/requests/42",
      extra=link_to_request(db, 42))
drop("APP_BASE_URL")

hr_user = db.query(User).filter(User.email == "hr@medfarmu.ru").first()
drop("LIMITS_EDITORS")
check("HR без списка лимиты не правит", can_edit_limits(db, hr_user) is False)
put("LIMITS_EDITORS", "hr@medfarmu.ru")
check("почта из списка в базе даёт право правки", can_edit_limits(db, hr_user) is True)
drop("LIMITS_EDITORS")
check("список убрали — право пропало", can_edit_limits(db, hr_user) is False)

print("\n--- 4. Последний вход ---")
from app.api.auth import login
from app.schemas.schemas import LoginIn

class _FakeRequest:
    """Заглушка запроса: эндпоинту нужен только адрес обратившегося."""
    client = type("C", (), {"host": "127.0.0.1"})()

director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
# Настоящий вход директора идёт через домен (учётка заперта с июня 2025, живёт
# только через дверь-переход) — гонять его сюда через локальный пароль нельзя:
# при AD_LOGIN_ENABLED=true это был бы настоящий неверный bind по его доменной
# учётке. Поэтому на время проверки ДУШИМ переключатель (тот же приём, что
# ниже в блоке 7 для ONEC_ENABLED) и восстанавливаем и его, и last_login_at.
was_ad = cfg.AD_LOGIN_ENABLED
login_before = director.last_login_at
cfg.AD_LOGIN_ENABLED = False
try:
    director.last_login_at = None
    db.commit()
    login(LoginIn(email="nikolay.bordey@medfarmu.ru", password="test123456"), _FakeRequest(), db)
    db.refresh(director)
    check("после входа записано время последнего входа", director.last_login_at is not None,
          extra=str(director.last_login_at))
finally:
    cfg.AD_LOGIN_ENABLED = was_ad
    director.last_login_at = login_before
    db.commit()

print("\n--- 5. Люди и роли ---")
from fastapi import HTTPException
from app.api.admin import list_users, change_role
from app.schemas.schemas import RoleIn
from app.models.models import AuditLog

admin_user = db.query(User).filter(User.role == Role.ADMIN).first()
admin_count = db.query(User).filter(User.role == Role.ADMIN).count()
check("в базе ровно один администратор — иначе проверка «последний администратор» ничего не докажет "
      "(и её нельзя запускать, второй администратор снимет реального)",
      admin_count == 1, extra=str(admin_count))

def fails(fn, code):
    try:
        fn(); return False
    except HTTPException as exc:
        return exc.status_code == code

view = list_users(db, admin_user)
check("список учётных записей не пуст", len(view["rows"]) > 0)
row = [r for r in view["rows"] if r["email"] == "hr@medfarmu.ru"][0]
check("в строке есть роль и её человеческое название",
      row["role"] == Role.HR and row["role_title"] == Role.TITLES[Role.HR])
check("в строке видно, нашлась ли карточка в справочнике 1С", "in_directory" in row)
check("список допустимых ролей отдан вместе с людьми",
      len(view["roles"]) == len(Role.ALL))
check("не администратору список не отдаётся",
      fails(lambda: list_users(db, hr_user), 403))

# Роли обеих задетых учёток (hr@ и администратора) ниже временно меняются —
# запоминаем исходные значения и гарантированно возвращаем их в finally,
# даже если посреди блока что-то упадёт (иначе другие тесты вроде
# test_ticketing.py молча сломаются на «неправильной» роли hr@).
hr_row_id = row["id"]
hr_row_original_role = row["role"]
admin_original_role = admin_user.role

try:
    before = db.query(AuditLog).count()
    change_role(row["id"], RoleIn(role=Role.OFFICE_MANAGER), db, admin_user); db.commit()
    check("роль сменилась", db.get(User, row["id"]).role == Role.OFFICE_MANAGER)
    entry = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
    check("в журнале видно прежнюю и новую роль",
          "HR-отдел" in (entry.details or "") and "Офис-менеджер" in (entry.details or ""),
          extra=entry.details)
    change_role(row["id"], RoleIn(role=Role.HR), db, admin_user); db.commit()

    after = db.query(AuditLog).count()
    change_role(row["id"], RoleIn(role=Role.HR), db, admin_user); db.commit()
    check("роль не изменилась — журнал не засоряется", db.query(AuditLog).count() == after)

    check("неизвестная роль отклонена",
          fails(lambda: change_role(row["id"], RoleIn(role="начальник"), db, admin_user), 422))
    check("не администратор роль не меняет",
          fails(lambda: change_role(row["id"], RoleIn(role=Role.ADMIN), db, hr_user), 403))

    if admin_count == 1:
        check("последний администратор не может разжаловать сам себя",
              fails(lambda: change_role(admin_user.id, RoleIn(role=Role.EMPLOYEE), db, admin_user), 422))
    else:
        print("  [SKIP] «последний администратор не может разжаловать сам себя» — "
              "в базе не один администратор, запускать проверку небезопасно")
finally:
    u = db.get(User, hr_row_id)
    if u is not None:
        u.role = hr_row_original_role
    a = db.get(User, admin_user.id)
    if a is not None:
        a.role = admin_original_role
    db.commit()

print("\n--- 6. Настройки на экране ---")
from app.api.admin import get_settings, save_settings
from app.schemas.schemas import SettingsIn, SettingIn

# TITUL_EMAIL (реальный получатель «Титула») и EMAIL_ENABLED ниже временно
# перезаписываются фиктивными значениями — запоминаем, что было в базе ДО блока,
# и гарантированно возвращаем в finally, даже если что-то посреди блока упадёт
# (иначе в базе может остаться фиктивный адрес бухгалтерии вместо настоящего).
def snapshot(key):
    row = db.get(Setting, key)
    return row.value if row is not None else None

def restore(key, original_value):
    row = db.get(Setting, key)
    if original_value is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(Setting(key=key, value=original_value))
    else:
        row.value = original_value
    db.commit()

titul_email_before = snapshot("TITUL_EMAIL")
email_enabled_before = snapshot("EMAIL_ENABLED")

try:
    drop("TITUL_EMAIL"); drop("EMAIL_ENABLED")
    view = get_settings(db, admin_user)
    check("отданы все редактируемые настройки", len(view["editable"]) == len(appsettings.EDITABLE))
    titul = [f for f in view["editable"] if f["key"] == "TITUL_EMAIL"][0]
    check("у настройки есть человеческое название и подсказка",
          titul["title"] and titul["hint"])
    check("значение без строки в базе помечено как «из файла»", titul["from_env"] is True)

    # Сохранение значения, СОВПАДАЮЩЕГО с .env, когда строки в базе ещё нет, не
    # должно создавать строку — иначе настройка молча «прилипает» к базе и
    # перестаёт следовать за файлом (ничего не изменилось, а from_env стало бы false).
    save_settings(SettingsIn(items=[SettingIn(key="TITUL_EMAIL", value=cfg.TITUL_EMAIL)]),
                  db, admin_user); db.commit()
    check("сохранение значения, равного .env, не создаёт строку в базе",
          db.get(Setting, "TITUL_EMAIL") is None)
    check("после такого сохранения настройка всё ещё читается как «из файла»",
          [f for f in get_settings(db, admin_user)["editable"]
           if f["key"] == "TITUL_EMAIL"][0]["from_env"] is True)

    check("нередактируемые выключатели показаны справочно",
          any(f["key"] == "AD_LOGIN_ENABLED" for f in view["readonly"]))
    check("третья дверь входа (переход с корпоративного портала) тоже показана",
          any(f["key"] == "PORTAL_HANDOFF_SECRET" for f in view["readonly"]))
    check("не администратору настройки не отдаются",
          fails(lambda: get_settings(db, hr_user), 403))

    before = db.query(AuditLog).count()
    save_settings(SettingsIn(items=[SettingIn(key="TITUL_EMAIL", value="buh@example.com")]),
                  db, admin_user); db.commit()
    check("настройка сохранилась", appsettings.get_str(db, "TITUL_EMAIL") == "buh@example.com")
    entry = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
    check("в журнале прежнее и новое значение",
          "buh@example.com" in (entry.details or "") and "→" in (entry.details or ""),
          extra=entry.details)
    check("значение помечено как «изменено на портале»",
          [f for f in get_settings(db, admin_user)["editable"]
           if f["key"] == "TITUL_EMAIL"][0]["from_env"] is False)

    after = db.query(AuditLog).count()
    save_settings(SettingsIn(items=[SettingIn(key="TITUL_EMAIL", value="buh@example.com")]),
                  db, admin_user); db.commit()
    check("повторное сохранение того же значения журнал не засоряет",
          db.query(AuditLog).count() == after)

    # Выключатель, включённый в .env (не тот же самый EMAIL_ENABLED=false из
    # рабочего файла, поэтому душим cfg на время проверки): значение на экране
    # должно читаться строкой «true», а не Python-строкой «True» — иначе
    # переключение тумблера выключить-включить обратно шлёт "true" против
    # прежнего "True" и засоряет журнал изменением, которого не было.
    was_email_enabled = cfg.EMAIL_ENABLED
    cfg.EMAIL_ENABLED = True
    try:
        drop("EMAIL_ENABLED")
        shown = [f for f in get_settings(db, admin_user)["editable"]
                 if f["key"] == "EMAIL_ENABLED"][0]["value"]
        check("включённый в .env выключатель на экране читается как «true», не «True»",
              shown == "true", extra=shown)

        # На экране тумблер щёлкают туда-обратно в браузере (выключить → включить)
        # ДО нажатия «Сохранить» — на сервер уходит один PUT с итоговым значением,
        # равным тому, что уже было. Здесь это и моделируем: одно сохранение того
        # же «true», которое уже стоит в .env.
        before_toggle = db.query(AuditLog).count()
        result = save_settings(SettingsIn(items=[SettingIn(key="EMAIL_ENABLED", value="true")]),
                                db, admin_user); db.commit()
        check("выключить-и-включить обратно выключатель ничего не сохраняет "
              "(не пишет живой EMAIL_ENABLED=true в базу)",
              result == {"saved": 0, "changes": []}, extra=str(result))
        check("выключить-и-включить обратно выключатель журнал не засоряет",
              db.query(AuditLog).count() == before_toggle)
    finally:
        cfg.EMAIL_ENABLED = was_email_enabled
        drop("EMAIL_ENABLED")

    check("ключ вне белого списка отклонён",
          fails(lambda: save_settings(
              SettingsIn(items=[SettingIn(key="SECRET_KEY", value="ой")]), db, admin_user), 422))
    check("негодное значение отклонено",
          fails(lambda: save_settings(
              SettingsIn(items=[SettingIn(key="APP_BASE_URL", value="portal")]), db, admin_user), 422))
    check("после отказов настройка не изменилась",
          appsettings.get_str(db, "TITUL_EMAIL") == "buh@example.com")
    check("не администратор настройки не сохраняет",
          fails(lambda: save_settings(
              SettingsIn(items=[SettingIn(key="TITUL_EMAIL", value="x@y.ru")]), db, hr_user), 403))

    save_settings(SettingsIn(items=[SettingIn(key="TITUL_EMAIL", value=None)]), db, admin_user)
    db.commit()
    check("сброс вернул значение из файла", appsettings.get_str(db, "TITUL_EMAIL") == cfg.TITUL_EMAIL,
          extra=appsettings.get_str(db, "TITUL_EMAIL"))
finally:
    restore("TITUL_EMAIL", titul_email_before)
    restore("EMAIL_ENABLED", email_enabled_before)

print("\n--- 7. Состояние системы ---")
from app.api.admin import health, check_1c
from app.models.models import Request, Stage

state = health(db, admin_user)
check("состояние почты отдано", "enabled" in state["email"] and "last_day_total" in state["email"])
check("выключатели интеграций отданы списком",
      {i["key"] for i in state["integrations"]} >= {"onec", "ad", "corteos", "mail_imap"},
      extra=str([i["key"] for i in state["integrations"]]))
check("возраст резервной копии есть в ответе (пусть и пустой)", "age_hours" in state["backup"])

stage_counts = {s["stage"]: s["count"] for s in state["stages"]}
real = db.query(Request).filter(Request.stage == Stage.DIRECTOR_REVIEW).count()
check("заявки по этапам посчитаны верно",
      stage_counts.get(Stage.DIRECTOR_REVIEW, 0) == real,
      extra=f"{stage_counts.get(Stage.DIRECTOR_REVIEW, 0)} vs {real}")

# EMAIL_ENABLED ниже временно перезаписывается — запоминаем, что было в базе ДО блока
# (тот же приём, что в блоках 5 и 6), и гарантированно возвращаем в finally.
email_enabled_before_7 = snapshot("EMAIL_ENABLED")
try:
    put("EMAIL_ENABLED", "true")
    check("состояние показывает выключатель из базы, а не из файла",
          health(db, admin_user)["email"]["enabled"] is True)
finally:
    restore("EMAIL_ENABLED", email_enabled_before_7)

check("не администратору состояние не отдаётся", fails(lambda: health(db, hr_user), 403))

# Проверка связи с 1С. Выключатель гасим НАСИЛЬНО на время проверки: в рабочем .env
# стоит ONEC_ENABLED=true и адрес БОЕВОЙ базы зарплаты — тест не имеет права туда
# ходить (в CLAUDE.md прямой запрет гонять зонды по боевой базе).
was_onec = cfg.ONEC_ENABLED
cfg.ONEC_ENABLED = False
try:
    res = check_1c(admin_user)
    check("при выключенной 1С проверка честно говорит это, а не падает",
          res["ok"] is False and "1С" in res["detail"], extra=str(res))
    check("не администратор связь с 1С не проверяет", fails(lambda: check_1c(hr_user), 403))
finally:
    cfg.ONEC_ENABLED = was_onec

print(f"\nИТОГО: OK: {ok}, FAIL: {fail}")
sys.exit(1 if fail else 0)
