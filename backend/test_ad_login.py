# -*- coding: utf-8 -*-
"""Вход через AD: раскладка ролей и почта. Живой каталог НЕ нужен — данные поддельные.
Запуск: python test_ad_login.py"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  (миграции + сиды при импорте)
from mfo_sso import AdUser, Config
from app.core.config import settings
from app.models.db import SessionLocal
from app.models.models import Role
from app.services.ad_login import portal_role_for, email_key, has_real_email, resolve_ad_role, sso_config

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()

# Карта ролей как её задаст IT (названия групп условные)
cfg = Config(role_map=(
    ("director", frozenset({"Директора"})),
    ("hr", frozenset({"Отдел кадров"})),
    ("office_manager", frozenset({"Офис-менеджеры"})),
    ("admin", frozenset({"IT"})),
))

print("=== Роль из групп AD ===")
check("группа директоров → директор",
      resolve_ad_role(frozenset({"Директора"}), cfg) == Role.DIRECTOR)
check("группа HR → HR", resolve_ad_role(frozenset({"Отдел кадров"}), cfg) == Role.HR)
check("регистр не важен", resolve_ad_role(frozenset({"дирекТОРА"}), cfg) == Role.DIRECTOR)
check("посторонняя группа → роли нет", resolve_ad_role(frozenset({"Курилка"}), cfg) is None)

print("=== Роль в портале ===")
staff = AdUser(username="ivanov.i", full_name="Иванов Иван Иванович",
               email="ivanov@medfarmu.ru", role=None, groups=frozenset({"Курилка"}))
check("нет наших групп → сотрудник", portal_role_for(staff, db) == Role.EMPLOYEE)

boss = AdUser(username="vinogradov.a", full_name="Виноградов Алексей Евгеньевич",
              email="vino@medfarmu.ru", role=None, groups=frozenset())
check("руководитель из справочника 1С → руководитель отдела",
      portal_role_for(boss, db) == Role.DEPT_HEAD)


# Настоящий конфликт: Виноградов ЕСТЬ в справочнике 1С и помечен там руководителем
# отдела (см. проверку выше — без групп он получает DEPT_HEAD). Даём ему группу
# директоров и смотрим, что победит группа, а не справочник. Роль в AdUser не
# подставляем готовой (role=None) — portal_role_for реально разложит её через
# resolve_ad_role(ad.groups), как в бою. portal_role_for конфиг не принимает —
# он сам зовёт sso_config() из настроек, поэтому на время проверки подменяем
# MFO_SSO_ROLE_MAP на карту с группой "Директора".
_orig_role_map = settings.MFO_SSO_ROLE_MAP
settings.MFO_SSO_ROLE_MAP = '{"director": ["Директора"]}'
try:
    director_conflict = AdUser(username="vinogradov.a", full_name="Виноградов Алексей Евгеньевич",
                                email="vino@medfarmu.ru", role=None, groups=frozenset({"Директора"}))
    check("группа директора выигрывает у справочника (руководитель отдела с группой директора)",
          portal_role_for(director_conflict, db) == Role.DIRECTOR)
finally:
    settings.MFO_SSO_ROLE_MAP = _orig_role_map

director = AdUser(username="bordey.n", full_name="Бордей Николай",
                  email="nikolay.bordey@medfarmu.ru", role=Role.DIRECTOR, groups=frozenset({"Директора"}))
check("готовая роль директора тоже проходит", portal_role_for(director, db) == Role.DIRECTOR)

print("=== MFO_SSO_ROLE_MAP: кривая настройка не роняет вход ===")
_orig_role_map = settings.MFO_SSO_ROLE_MAP
try:
    # Скаляр вместо списка групп.
    settings.MFO_SSO_ROLE_MAP = '{"admin": 5}'
    try:
        sso_config()
        check("скаляр вместо списка групп не роняет sso_config()", True)
    except Exception as exc:  # noqa: BLE001
        check("скаляр вместо списка групп не роняет sso_config()", False, f"бросило: {exc!r}")

    # null вместо списка групп.
    settings.MFO_SSO_ROLE_MAP = '{"admin": null}'
    try:
        sso_config()
        check("null вместо списка групп не роняет sso_config()", True)
    except Exception as exc:  # noqa: BLE001
        check("null вместо списка групп не роняет sso_config()", False, f"бросило: {exc!r}")

    # Синтаксически неверный JSON.
    settings.MFO_SSO_ROLE_MAP = "{не json"
    try:
        sso_config()
        check("битый JSON не роняет sso_config()", True)
    except Exception as exc:  # noqa: BLE001
        check("битый JSON не роняет sso_config()", False, f"бросило: {exc!r}")

    # Строка вместо списка — валидный случай, должна пониматься как список из одной группы.
    settings.MFO_SSO_ROLE_MAP = '{"hr": "Отдел кадров"}'
    parsed = sso_config()
    check("строка вместо списка групп → список из одной группы",
          parsed.role_map == (("hr", frozenset({"Отдел кадров"})),))
finally:
    settings.MFO_SSO_ROLE_MAP = _orig_role_map

print("=== Почта ===")
check("почта из AD", email_key(staff) == "ivanov@medfarmu.ru")
nomail = AdUser(username="petrov.p", full_name="Петров Пётр", email=None)
check("нет почты → ключом логин", email_key(nomail) == "petrov.p")
check("логин не считается почтой", has_real_email("petrov.p") is False)
check("адрес считается почтой", has_real_email("ivanov@medfarmu.ru") is True)

print("=== Учётная запись из AD ===")
from app.services.ad_login import ad_get_or_create
from app.models.models import User

probe = AdUser(username="testuser.ad", full_name="Тестовый Пользователь AD",
               email="testuser.ad@medfarmu.ru", groups=frozenset())
u1 = ad_get_or_create(db, probe)
check("учётка заводится сама", u1.id is not None and u1.email == "testuser.ad@medfarmu.ru")
check("роль по умолчанию — сотрудник", u1.role == Role.EMPLOYEE)

u2 = ad_get_or_create(db, probe)
check("повторный вход не плодит учётки", u2.id == u1.id)

# Роль администратора выдана вручную — вход из AD её не понижает
u2.role = Role.ADMIN
db.flush()
u3 = ad_get_or_create(db, probe)
check("выданная вручную роль администратора сохраняется", u3.role == Role.ADMIN)

db.rollback()

db.close()
print(f"\nИтого: {ok} OK, {fail} FAIL")
sys.exit(1 if fail else 0)
