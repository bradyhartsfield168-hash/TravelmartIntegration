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

print("=== Правка 4: живые проверки через TestClient ===")
# Делаем это ПЕРВЫМ делом, до того как `db` наберёт непрочитанные flush-без-commit
# правки (они появятся ниже по файлу): TestClient ходит через СВОЮ сессию БД
# (get_db создаёт новую), значит нужен настоящий commit — а на SQLite это ждёт
# снятия блокировки с любой другой открытой сессии с незакоммиченной записью.
from app.core.security import hash_password
from app.models.models import User
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

# 1. AD_LOGIN_ENABLED=true: верный ЛОКАЛЬНЫЙ пароль не должен пускать.
db2 = SessionLocal()
local_user = User(full_name="Локальный Тест AD", email="ad.local.test@medfarmu.ru",
                   role=Role.EMPLOYEE, password_hash=hash_password("localpass1"))
db2.add(local_user)
db2.commit()
_orig_ad_enabled = settings.AD_LOGIN_ENABLED
settings.AD_LOGIN_ENABLED = True
try:
    resp = client.post("/api/auth/login", json={"email": local_user.email, "password": "localpass1"})
    check("верный локальный пароль НЕ пускает при включённом AD",
          resp.status_code == 401, resp.status_code)
finally:
    settings.AD_LOGIN_ENABLED = _orig_ad_enabled
    db2.delete(local_user)
    db2.commit()
    db2.close()

# 2. /api/auth/sso с неверным общим секретом -> 401.
_orig_sso = settings.PROXY_SSO_ENABLED
_orig_secret = settings.PROXY_SSO_SECRET
settings.PROXY_SSO_ENABLED = True
settings.PROXY_SSO_SECRET = "правильный-секрет"
try:
    resp = client.post("/api/auth/sso",
                        headers={"X-Auth-Gateway": "wrong-secret", "X-Remote-User": "ivanov.i"})
    check("SSO с неверным секретом -> 401", resp.status_code == 401, resp.status_code)
finally:
    settings.PROXY_SSO_ENABLED = _orig_sso
    settings.PROXY_SSO_SECRET = _orig_secret

# 3. PROXY_SSO_ENABLED=false -> 404, и каталог при этом не трогаем.
import app.services.ad_login as ad_login_mod
called = {"n": 0}


def _fake_lookup(username):
    called["n"] += 1
    return None


_orig_lookup = ad_login_mod.lookup_ad_user
ad_login_mod.lookup_ad_user = _fake_lookup
_orig_sso2 = settings.PROXY_SSO_ENABLED
settings.PROXY_SSO_ENABLED = False
try:
    resp = client.post("/api/auth/sso",
                        headers={"X-Auth-Gateway": "anything", "X-Remote-User": "ivanov.i"})
    check("SSO выключен -> 404", resp.status_code == 404, resp.status_code)
    check("SSO выключен -> каталог НЕ вызывался", called["n"] == 0, called["n"])
finally:
    settings.PROXY_SSO_ENABLED = _orig_sso2
    ad_login_mod.lookup_ad_user = _orig_lookup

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

print("=== Правка 2: пустая карта ролей не понижает существующего согласующего ===")
existing_dir = User(full_name="Директор Существующий", email="director.existing@medfarmu.ru",
                     role=Role.DIRECTOR, password_hash="x")
db.add(existing_dir)
db.flush()

_orig_role_map = settings.MFO_SSO_ROLE_MAP
settings.MFO_SSO_ROLE_MAP = ""  # IT ещё не прислали названия групп
try:
    ad_same = AdUser(username="director.existing", full_name="Директор Существующий",
                      email="director.existing@medfarmu.ru", role=None, groups=frozenset())
    updated = ad_get_or_create(db, ad_same)
    check("пустая карта ролей: роль директора не слетела на «Сотрудник»",
          updated.role == Role.DIRECTOR, updated.role)
finally:
    settings.MFO_SSO_ROLE_MAP = _orig_role_map

print("=== Правка 3: учётка не задваивается, когда почта появилась позже логина ===")
login_only = AdUser(username="pozdnyakov.p", full_name="Поздняков Пётр", email=None, groups=frozenset())
u_first = ad_get_or_create(db, login_only)
check("сначала учётка заводится по логину (почты в AD ещё нет)", u_first.email == "pozdnyakov.p")

with_mail = AdUser(username="pozdnyakov.p", full_name="Поздняков Пётр",
                    email="pozdnyakov.p@medfarmu.ru", groups=frozenset())
u_second = ad_get_or_create(db, with_mail)
check("как только появилась почта — та же учётка, не вторая", u_second.id == u_first.id)
check("почта у учётки обновилась на настоящую", u_second.email == "pozdnyakov.p@medfarmu.ru")
count = db.query(User).filter(User.full_name == "Поздняков Пётр").count()
check("в базе всего одна учётка", count == 1, count)

print("=== Правка 1: разбор логина/почты, спецсимволы ===")
from app.services.ad_login import find_login, ad_password_login

_orig_ldap_user = settings.LDAP_BIND_USER
_orig_ldap_pass = settings.LDAP_BIND_PASSWORD
try:
    # LDAP не настроен (нет сервисной учётки) — find_login честно отдаёт None,
    # без обращения к сети и без падения.
    settings.LDAP_BIND_USER = ""
    settings.LDAP_BIND_PASSWORD = ""
    check("find_login без настроенного LDAP -> None", find_login("ivanov@medfarmu.ru") is None)
    check("find_login на спецсимволах не падает", find_login("iv(an*ov)\\x@medfarmu.ru") is None)
    check("ad_password_login без LDAP -> None (не 500)", ad_password_login("ivanov.i", "любой") is None)
finally:
    settings.LDAP_BIND_USER = _orig_ldap_user
    settings.LDAP_BIND_PASSWORD = _orig_ldap_pass

db.rollback()

db.close()
print(f"\nИтого: {ok} OK, {fail} FAIL")
sys.exit(1 if fail else 0)
