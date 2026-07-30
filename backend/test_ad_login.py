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

import app.services.ad_login as ad_login_mod  # нужен пораньше — тест 1 тоже подменяет функции

# 1. AD_LOGIN_ENABLED=true: верный ЛОКАЛЬНЫЙ пароль не должен пускать.
# Сервисную учётку задаём фиктивную (непустую), а сам поиск в домене подменяем —
# иначе сработает новая проверка "Важное 6" (AD включён, но не настроен -> 503) или
# тест попытается стучаться в реальный домен, которого здесь нет.
db2 = SessionLocal()
local_user = User(full_name="Локальный Тест AD", email="ad.local.test@medfarmu.ru",
                   role=Role.EMPLOYEE, password_hash=hash_password("localpass1"))
db2.add(local_user)
db2.commit()
_orig_ad_enabled = settings.AD_LOGIN_ENABLED
_orig_bind_user1 = settings.LDAP_BIND_USER
_orig_bind_pass1 = settings.LDAP_BIND_PASSWORD
_orig_ad_pwd_login1 = ad_login_mod.ad_password_login
settings.AD_LOGIN_ENABLED = True
settings.LDAP_BIND_USER = "svc.test"
settings.LDAP_BIND_PASSWORD = "svc.pass"
ad_login_mod.ad_password_login = lambda *a, **kw: None  # каталог "настроен", но никого не находит
try:
    resp = client.post("/api/auth/login", json={"email": local_user.email, "password": "localpass1"})
    check("верный локальный пароль НЕ пускает при включённом AD",
          resp.status_code == 401, resp.status_code)
finally:
    settings.AD_LOGIN_ENABLED = _orig_ad_enabled
    settings.LDAP_BIND_USER = _orig_bind_user1
    settings.LDAP_BIND_PASSWORD = _orig_bind_pass1
    ad_login_mod.ad_password_login = _orig_ad_pwd_login1
    db2.delete(local_user)
    db2.commit()
    db2.close()

# 1б. Повторное ревью, правка 5: AD_LOGIN_ENABLED=False (обычный режим сейчас) —
# верный ЛОКАЛЬНЫЙ пароль ДОЛЖЕН пускать. Раньше эта сторона не проверялась вовсе.
db2b = SessionLocal()
local_user_ok = User(full_name="Локальный Тест Обычный", email="ad.local.ok@medfarmu.ru",
                     role=Role.EMPLOYEE, password_hash=hash_password("localpass2"))
db2b.add(local_user_ok)
db2b.commit()
_orig_ad_enabled_b = settings.AD_LOGIN_ENABLED
settings.AD_LOGIN_ENABLED = False
try:
    resp = client.post("/api/auth/login", json={"email": local_user_ok.email, "password": "localpass2"})
    check("верный локальный пароль пускает при выключенном AD", resp.status_code == 200, resp.status_code)
finally:
    settings.AD_LOGIN_ENABLED = _orig_ad_enabled_b
    db2b.delete(local_user_ok)
    db2b.commit()
    db2b.close()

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

    # ВАЖНОЕ 5: опечатка в названии роли ("Director" вместо "director") не должна
    # молча превращаться в непонятную роль — её нужно пропустить, а не принять.
    settings.MFO_SSO_ROLE_MAP = '{"Director": ["Директора"], "hr": ["Отдел кадров"]}'
    parsed_typo = sso_config()
    check("неизвестная роль с опечаткой (Director) отброшена",
          not any(r == "Director" for r, _ in parsed_typo.role_map), parsed_typo.role_map)
    check("верная роль (hr) рядом с опечаткой не пострадала",
          any(r == "hr" for r, _ in parsed_typo.role_map), parsed_typo.role_map)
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

print("=== КРИТИЧЕСКОЕ 1: ФИО из домена не затирает вслепую связку со справочником 1С ===")
# "Виноградов Алексей Евгеньевич" уже проверен выше (см. "руководитель из справочника
# 1С") как реально существующий в справочнике 1С, полной формой ФИО. Короткая форма
# "Виноградов Алексей" (без отчества) в справочнике не встречается.
from app.services.employees import find_employee
assert find_employee(db, "Виноградов Алексей Евгеньевич") is not None, \
    "тест полагается на то, что полное ФИО есть в справочнике 1С (проверено выше)"
assert find_employee(db, "Виноградов Алексей") is None, \
    "тест полагается на то, что короткой формы ФИО в справочнике 1С нет"

short_form_user = User(full_name="Виноградов Алексей", email="vinogradov.short@medfarmu.ru",
                       role=Role.EMPLOYEE, password_hash="x")
db.add(short_form_user)
db.flush()
ad_full_form = AdUser(username="vinogradov.short", full_name="Виноградов Алексей Евгеньевич",
                      email="vinogradov.short@medfarmu.ru", role=None, groups=frozenset())
updated_to_full = ad_get_or_create(db, ad_full_form)
check("ФИО из каталога есть в справочнике 1С -> записывается",
      updated_to_full.full_name == "Виноградов Алексей Евгеньевич", updated_to_full.full_name)

full_form_user = User(full_name="Виноградов Алексей Евгеньевич", email="vinogradov.full@medfarmu.ru",
                      role=Role.EMPLOYEE, password_hash="x")
db.add(full_form_user)
db.flush()
ad_short_form = AdUser(username="vinogradov.full", full_name="Виноградов Алексей",
                       email="vinogradov.full@medfarmu.ru", role=None, groups=frozenset())
kept_full = ad_get_or_create(db, ad_short_form)
check("ФИО из каталога в справочнике НЕТ, а прежнее ЕСТЬ -> прежнее сохраняется",
      kept_full.full_name == "Виноградов Алексей Евгеньевич", kept_full.full_name)

print("=== Важное 1 (новое): НОВАЯ учётка руководителя заводится с короткой формой ФИО из каталога ===")
# Раньше эта беда была починена только для УЖЕ заведённых учёток (см. "КРИТИЧЕСКОЕ 1"
# выше). Но вход только через домен — значит учётки будут заводиться ПЕРВЫМ входом,
# и короткая форма ФИО из каталога должна сводиться со справочником 1С ещё ДО того,
# как считается роль — иначе новый руководитель молча получает «Сотрудника».
new_boss_ad = AdUser(username="vinogradov.newhire", full_name="Виноградов Алексей",
                      email="vinogradov.newhire@medfarmu.ru", role=None, groups=frozenset())
new_boss_user = ad_get_or_create(db, new_boss_ad)
check("новая учётка с короткой формой ФИО получает роль руководителя отдела",
      new_boss_user.role == Role.DEPT_HEAD, new_boss_user.role)
check("ФИО в учётке — каноническое (полное, с отчеством), а не короткое из каталога",
      new_boss_user.full_name == "Виноградов Алексей Евгеньевич", new_boss_user.full_name)

print("=== Важное 1 (новое): два совпадения по началу строки -> каноническое ФИО НЕ подставляется ===")
# Заводим в справочнике двух однофамильцев с одинаковой «Фамилия Имя», разными
# отчествами — короткая форма из каталога совпадает с началом ОБОИХ, и по правилу
# однозначности каноническое ФИО подставляться не должно (уберём их за собой).
from app.models.models import Employee
amb1 = Employee(full_name="Сидоров Пётр Иванович", organization="МФО",
                category=Employee.CAT_STAFF, is_active=True)
amb2 = Employee(full_name="Сидоров Пётр Петрович", organization="МФО",
                category=Employee.CAT_STAFF, is_active=True)
db.add(amb1)
db.add(amb2)
db.flush()
try:
    ambiguous_ad = AdUser(username="sidorov.p", full_name="Сидоров Пётр",
                          email="sidorov.p.ambiguous@medfarmu.ru", role=None, groups=frozenset())
    ambiguous_user = ad_get_or_create(db, ambiguous_ad)
    check("два совпадения по началу строки -> каноническое ФИО не подставилось "
          "(осталось как пришло из каталога)",
          ambiguous_user.full_name == "Сидоров Пётр", ambiguous_user.full_name)
    check("роль в этом случае — «Сотрудник» (отдел по справочнику не определился)",
          ambiguous_user.role == Role.EMPLOYEE, ambiguous_user.role)
finally:
    db.delete(amb1)
    db.delete(amb2)
    db.flush()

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

print("=== Повторное ревью, правка 4: у email есть предел длины ===")
from pydantic import ValidationError
from app.schemas.schemas import LoginIn

try:
    LoginIn(email="a" * 255, password="x")
    check("email длиннее 254 символов отклоняется", False)
except ValidationError:
    check("email длиннее 254 символов отклоняется", True)
check("email длиной ровно 254 символа принимается",
      LoginIn(email="a" * 254, password="x").email == "a" * 254)

print("=== Повторное ревью, правка 3: экранирование LDAP-фильтра само по себе ===")
from app.services.ad_login import _escape_ldap

check("( экранируется", _escape_ldap("(") == "\\28")
check(") экранируется", _escape_ldap(")") == "\\29")
check("* экранируется", _escape_ldap("*") == "\\2a")
check("\\ экранируется", _escape_ldap("\\") == "\\5c")
check("нулевой байт экранируется", _escape_ldap("\x00") == "\\00")
check("обратный слеш не экранируется дважды", _escape_ldap("a\\b") == "a\\5cb")
check("комбинация спецсимволов", _escape_ldap("(a*b)\\c\x00") == "\\28a\\2ab\\29\\5cc\\00")

print("=== Повторное ревью, правка 1: ищем в каталоге только людей, не берём первую наугад ===")
import ldap3


class _FakeEntry:
    def __init__(self, sam):
        self.sAMAccountName = sam


class _FakeConn:
    """Подменяет ldap3.Connection: без сети, отдаёт заранее заготовленные записи."""
    last_filter = None

    def __init__(self, *a, **kw):
        pass

    def search(self, base_dn, filt, search_scope=None, attributes=None):
        _FakeConn.last_filter = filt
        self.entries = _FakeConn.entries_to_return

    def unbind(self):
        pass


class _FakeServer:
    def __init__(self, *a, **kw):
        pass


_orig_conn, _orig_server = ldap3.Connection, ldap3.Server
_orig_ldap_url = settings.LDAP_URL
settings.LDAP_URL = "ldap://fake"
settings.LDAP_BIND_USER = "service.account"
settings.LDAP_BIND_PASSWORD = "any"
ldap3.Connection = _FakeConn
ldap3.Server = _FakeServer

warnings = []
_orig_warning = ad_login_mod.log.warning
ad_login_mod.log.warning = lambda msg, *a, **kw: warnings.append((msg, a))

try:
    # Одна запись — фильтр ограничен людьми и по mail, и по логину.
    _FakeConn.entries_to_return = [_FakeEntry("ivanov.i")]
    result = find_login("ivanov@medfarmu.ru")
    check("найденная одна запись — логин возвращается", result == "ivanov.i", result)
    check("фильтр по почте ограничен людьми",
          "(objectCategory=person)" in _FakeConn.last_filter
          and "(objectClass=user)" in _FakeConn.last_filter
          and "mail=ivanov@medfarmu.ru" in _FakeConn.last_filter,
          _FakeConn.last_filter)

    _FakeConn.entries_to_return = [_FakeEntry("petrov.p")]
    find_login("petrov.p")
    check("фильтр по голому логину тоже ограничен людьми",
          "(objectCategory=person)" in _FakeConn.last_filter
          and "sAMAccountName=petrov.p" in _FakeConn.last_filter,
          _FakeConn.last_filter)

    # Несколько записей на один фильтр (тёзка/группа/общий ящик) — честный отказ,
    # а не первая попавшаяся запись.
    warnings.clear()
    _FakeConn.entries_to_return = [_FakeEntry("hr.mailbox"), _FakeEntry("kabanova.v")]
    result = find_login("hr@medfarmu.ru")
    check("несколько найденных записей -> None, не берём первую наугад", result is None, result)
    check("про неоднозначные записи пишем предупреждение с их числом",
          any(2 in a for _, a in warnings), warnings)
finally:
    ldap3.Connection = _orig_conn
    ldap3.Server = _orig_server
    settings.LDAP_URL = _orig_ldap_url
    settings.LDAP_BIND_USER = _orig_ldap_user
    settings.LDAP_BIND_PASSWORD = _orig_ldap_pass
    ad_login_mod.log.warning = _orig_warning

print("=== Повторное ревью, правка 2: карта ролей заполнена ЧАСТИЧНО (не пустая!) ===")
# Сценарий из ревью: IT прислали ТОЛЬКО группу для администратора. Карта уже не
# пустая — старая защита («если не cfg.role_map») тут же выключилась бы для всех
# остальных ролей. Директор без группы «IT» не должен провалиться в «Сотрудника».
director2 = User(full_name="Директор Частичная Карта", email="director.partial@medfarmu.ru",
                  role=Role.DIRECTOR, password_hash="x")
db.add(director2)
db.flush()
_orig_role_map2 = settings.MFO_SSO_ROLE_MAP
settings.MFO_SSO_ROLE_MAP = '{"admin": ["IT"]}'
try:
    ad_same2 = AdUser(username="director.partial", full_name="Директор Частичная Карта",
                       email="director.partial@medfarmu.ru", role=None, groups=frozenset())
    updated2 = ad_get_or_create(db, ad_same2)
    check("частичная карта (только admin): роль директора без своей группы не слетела",
          updated2.role == Role.DIRECTOR, updated2.role)
finally:
    settings.MFO_SSO_ROLE_MAP = _orig_role_map2

# Обратная сторона правила: роль текущего пользователя ЕСТЬ среди ролей карты
# (значит эта роль картой управляется) — человека убрали из группы HR, роль
# должна пересчитаться (уйти на запасной вариант, а не остаться HR навсегда).
hr_user = User(full_name="Уволенный ИзHR", email="hr.removed@medfarmu.ru",
               role=Role.HR, password_hash="x")
db.add(hr_user)
db.flush()
_orig_role_map3 = settings.MFO_SSO_ROLE_MAP
settings.MFO_SSO_ROLE_MAP = '{"hr": ["Отдел кадров"]}'
try:
    ad_no_group = AdUser(username="hr.removed", full_name="Уволенный ИзHR",
                          email="hr.removed@medfarmu.ru", role=None, groups=frozenset())
    updated3 = ad_get_or_create(db, ad_no_group)
    check("роль HR управляется картой -> пересчиталась, когда группу убрали",
          updated3.role != Role.HR, updated3.role)
finally:
    settings.MFO_SSO_ROLE_MAP = _orig_role_map3

# И симметрично: человека ДОБАВИЛИ в группу HR — роль должна назначиться.
new_hire = User(full_name="Новый Кадровик", email="hr.newhire@medfarmu.ru",
                role=Role.EMPLOYEE, password_hash="x")
db.add(new_hire)
db.flush()
_orig_role_map4 = settings.MFO_SSO_ROLE_MAP
settings.MFO_SSO_ROLE_MAP = '{"hr": ["Отдел кадров"]}'
try:
    ad_with_group = AdUser(username="hr.newhire", full_name="Новый Кадровик",
                           email="hr.newhire@medfarmu.ru", role=None, groups=frozenset({"Отдел кадров"}))
    updated4 = ad_get_or_create(db, ad_with_group)
    check("человека добавили в группу HR -> роль назначилась",
          updated4.role == Role.HR, updated4.role)
finally:
    settings.MFO_SSO_ROLE_MAP = _orig_role_map4

db.rollback()

print("=== Важное 1 (испр.): каталог недоступен -> честный 503, БЕЗ подмены самой функции входа ===")
# Раньше тест подменял ad_password_login целиком — это проверяло только то, что
# auth.py умеет обработать AdUnavailable, а не то, что ad_login.py её реально
# бросает при сбое связи (на старой версии кода тест тоже бы прошёл). Теперь идём
# НАСТОЯЩИМ путём: подменяем ldap3.Connection на реально бросающий сетевую ошибку,
# запрос honestly проходит через find_login_with_dn -> _service_bind -> _is_connection_error.
from app.services.ad_login import AdUnavailable, TooManyAttempts
from ldap3.core.exceptions import LDAPBindError, LDAPSocketOpenError


class _NetworkDownConn:
    def __init__(self, *a, **kw):
        raise LDAPSocketOpenError("каталог не отвечает (подставлено тестом)")


_orig_conn_down, _orig_server_down = ldap3.Connection, ldap3.Server
_orig_ldap_url_down = settings.LDAP_URL
_orig_bind_user_unavail = settings.LDAP_BIND_USER
_orig_bind_pass_unavail = settings.LDAP_BIND_PASSWORD
ldap3.Connection = _NetworkDownConn
ldap3.Server = _FakeServer  # до реального обращения дело не доходит, нужна только заглушка
settings.LDAP_URL = "ldap://fake-down"
settings.AD_LOGIN_ENABLED = True
settings.LDAP_BIND_USER = "svc.test"
settings.LDAP_BIND_PASSWORD = "svc.pass"
try:
    resp = client.post("/api/auth/login", json={"email": "кто-угодно@medfarmu.ru", "password": "любой"})
    check("сбой связи с каталогом (настоящий путь) -> 503 (не 401)", resp.status_code == 503, resp.status_code)
finally:
    settings.AD_LOGIN_ENABLED = False
    settings.LDAP_BIND_USER = _orig_bind_user_unavail
    settings.LDAP_BIND_PASSWORD = _orig_bind_pass_unavail
    ldap3.Connection = _orig_conn_down
    ldap3.Server = _orig_server_down
    settings.LDAP_URL = _orig_ldap_url_down

print("=== Мелкое (испр.): неверный пароль СЕРВИСНОЙ учётки -> тоже 503, не тихое «не нашли» ===")
class _BadServiceCredsConn:
    def __init__(self, *a, **kw):
        raise LDAPBindError("invalid credentials (подставлено тестом)")


_orig_conn_bad, _orig_server_bad = ldap3.Connection, ldap3.Server
_orig_ldap_url_bad = settings.LDAP_URL
_orig_bind_user_bad = settings.LDAP_BIND_USER
_orig_bind_pass_bad = settings.LDAP_BIND_PASSWORD
ldap3.Connection = _BadServiceCredsConn
ldap3.Server = _FakeServer
settings.LDAP_URL = "ldap://fake-badsvc"
settings.LDAP_BIND_USER = "svc.wrongpass"
settings.LDAP_BIND_PASSWORD = "wrongpass"
try:
    from app.services.ad_login import find_login_with_dn
    try:
        find_login_with_dn("ivanov@medfarmu.ru")
        check("неверный пароль сервисной учётки -> AdUnavailable (не тихий None)", False)
    except AdUnavailable:
        check("неверный пароль сервисной учётки -> AdUnavailable (не тихий None)", True)
finally:
    ldap3.Connection = _orig_conn_bad
    ldap3.Server = _orig_server_bad
    settings.LDAP_URL = _orig_ldap_url_bad
    settings.LDAP_BIND_USER = _orig_bind_user_bad
    settings.LDAP_BIND_PASSWORD = _orig_bind_pass_bad

print("=== Важное 6: выключатель включён «в пустоту» (без сервисной учётки) -> 503 ===")
_orig_bind_user_off = settings.LDAP_BIND_USER
_orig_bind_pass_off = settings.LDAP_BIND_PASSWORD
settings.AD_LOGIN_ENABLED = True
settings.LDAP_BIND_USER = ""
settings.LDAP_BIND_PASSWORD = ""
try:
    resp = client.post("/api/auth/login", json={"email": "кто-угодно@medfarmu.ru", "password": "любой"})
    check("AD включён, сервисная учётка пуста -> 503 (не 401)", resp.status_code == 503, resp.status_code)
finally:
    settings.AD_LOGIN_ENABLED = False
    settings.LDAP_BIND_USER = _orig_bind_user_off
    settings.LDAP_BIND_PASSWORD = _orig_bind_pass_off

print("=== Важное 4 (испр.): лимит неудачных попыток — по паре «адрес+логин», не по одному логину ===")
# Раньше лимит считался только по логину, а логин — рабочая почта, её знают все:
# посторонний, зная чужой адрес, мог пятью запросами закрыть человеку вход на
# 5 минут с ЕГО собственного компьютера. Чиним: считаем по паре адрес+логин.
# LDAP не настроен -> find_login_with_dn отдаёт None без обращения к сети (безопасно
# для теста), но лимит считается ДО этого шага — ровно то, что нужно проверить.
_orig_bind_user_rl = settings.LDAP_BIND_USER
_orig_bind_pass_rl = settings.LDAP_BIND_PASSWORD
settings.LDAP_BIND_USER = ""
settings.LDAP_BIND_PASSWORD = ""
rl_login = "rate.limit.test.user"
addr_a, addr_b = "10.0.0.11", "10.0.0.22"
try:
    # Предел обязан быть НИЖЕ доменного порога блокировки (в mfo.local это 3):
    # третья неудачная попытка не должна дойти до домена, иначе он запрёт учётку.
    from app.services import ad_login as _rl_mod
    check("предел попыток ниже доменного порога блокировки (3)", _rl_mod._RATE_LIMIT_MAX < 3,
          _rl_mod._RATE_LIMIT_MAX)
    check("окно подсчёта не короче доменного (10 минут)", _rl_mod._RATE_LIMIT_WINDOW_SEC >= 10 * 60,
          _rl_mod._RATE_LIMIT_WINDOW_SEC)
    for i in range(_rl_mod._RATE_LIMIT_MAX):
        result = ad_password_login(rl_login, "неверный", client_addr=addr_a)
        check(f"адрес A, попытка {i + 1}/{_rl_mod._RATE_LIMIT_MAX} доходит до домена "
              f"(входа всё равно нет)", result is None)
    try:
        ad_password_login(rl_login, "неверный", client_addr=addr_a)
        check("следующая попытка портал НЕ отдаёт домену -> TooManyAttempts", False)
    except TooManyAttempts:
        check("следующая попытка портал НЕ отдаёт домену -> TooManyAttempts", True)

    # Само исправление: тот же логин, но запрос с ДРУГОГО адреса — не заблокирован
    # чужими попытками (раньше был бы заблокирован, т.к. лимит был общим на логин).
    result_b = ad_password_login(rl_login, "неверный", client_addr=addr_b)
    check("тот же логин с ДРУГОГО адреса не заблокирован чужими попытками", result_b is None)

    other_login_result = ad_password_login("другой.логин.не.задет", "неверный", client_addr=addr_a)
    check("лимит считается по паре адрес+логин — другой логин им не задет",
          other_login_result is None)
finally:
    settings.LDAP_BIND_USER = _orig_bind_user_rl
    settings.LDAP_BIND_PASSWORD = _orig_bind_pass_rl
    ad_login_mod._failed_attempts.pop(ad_login_mod._rate_limit_key(rl_login, addr_a), None)
    ad_login_mod._failed_attempts.pop(ad_login_mod._rate_limit_key(rl_login, addr_b), None)
    ad_login_mod._failed_attempts.pop(ad_login_mod._rate_limit_key("другой.логин.не.задет", addr_a), None)

print("=== Мелкое: устаревшие записи лимита чистятся сами, словарь не растёт бесконечно ===")
import time as _time_mod
stale_key = ad_login_mod._rate_limit_key("stale.probe.user", "1.2.3.4")
ad_login_mod._failed_attempts[stale_key] = [_time_mod.monotonic() - ad_login_mod._RATE_LIMIT_WINDOW_SEC - 10]
ad_login_mod._check_rate_limit("someone.else", "9.9.9.9")  # любое обращение запускает чистку
check("устаревшая запись лимита вычищена сама (по чужой паре адрес+логин)",
      stale_key not in ad_login_mod._failed_attempts)

print("=== Поправки к данным каталога (реальные находки в домене 30.07.2026) ===")
from app.services.ad_login import apply_ad_fixes, _strip_service_host

# У кадров и админотдела в каталоге записан служебный адрес @exchange.medfarmu.ru,
# а работают они на @medfarmu.ru. Без поправки человек завёл бы ВТОРУЮ учётку.
kurbatova = AdUser(username="kurbatova.o", full_name="Курбатова Оксана",
                   email="oksana.kurbatova@exchange.medfarmu.ru",
                   groups=frozenset({"HR_head", "HR"}))
fixed = apply_ad_fixes(kurbatova)
check("служебный домен exchange. убран из почты", fixed.email == "oksana.kurbatova@medfarmu.ru", fixed.email)
check("ключ учётной записи — рабочая почта, а не служебная",
      email_key(fixed) == "oksana.kurbatova@medfarmu.ru", email_key(fixed))
check("обычная почта не трогается",
      _strip_service_host("ivanov@medfarmu.ru") == "ivanov@medfarmu.ru")
check("«exchange» внутри имени не считается служебным доменом",
      _strip_service_host("exchange.admin@medfarmu.ru") == "exchange.admin@medfarmu.ru")
check("нет почты — осталось «нет почты»", _strip_service_host(None) is None)

# Генеральный директор: группы «директор» в домене нет, состоит в IT, почта не заполнена.
_saved_over, _saved_map = settings.AD_LOGIN_OVERRIDES, settings.MFO_SSO_ROLE_MAP
settings.MFO_SSO_ROLE_MAP = '{"hr": ["HR"], "dept_head": ["Sales_department_head"], "admin": ["IT"]}'
bordey_raw = AdUser(username="bordey.n", full_name="Бордей Николай", email=None,
                    role=resolve_ad_role(frozenset({"IT", "Git"})), groups=frozenset({"IT", "Git"}))
check("без исключения директор по группам стал бы администратором", bordey_raw.role == Role.ADMIN, bordey_raw.role)

settings.AD_LOGIN_OVERRIDES = '{"bordey.n": {"role": "director", "email": "nikolay.bordey@medfarmu.ru"}}'
bordey = apply_ad_fixes(bordey_raw)
check("исключение по логину перебивает роль по группам", bordey.role == Role.DIRECTOR, bordey.role)
check("директору подставлена рабочая почта", bordey.email == "nikolay.bordey@medfarmu.ru", bordey.email)
check("директор с подставленной почтой может создавать заявки", has_real_email(bordey.email))
check("исключение не задело других", apply_ad_fixes(kurbatova).role != Role.DIRECTOR)
check("логин в исключении сверяется без учёта регистра и домена",
      apply_ad_fixes(AdUser(username="MFO\\Bordey.N", full_name="Бордей Николай")).role == Role.DIRECTOR)

settings.AD_LOGIN_OVERRIDES = '{"bordey.n": {"role": "ректор"}}'
check("неизвестная роль в исключении не применяется, а не роняет вход",
      apply_ad_fixes(bordey_raw).role == Role.ADMIN)
settings.AD_LOGIN_OVERRIDES = "{это не json"
check("кривой JSON исключений не ломает вход", apply_ad_fixes(bordey_raw).role == Role.ADMIN)
settings.AD_LOGIN_OVERRIDES = ""

# Руководитель отдела теперь может прийти прямо из группы AD, а не только из справочника 1С.
head = AdUser(username="petrova.s", full_name="Петрова Светлана Неизвестная Справочнику",
              email="petrova.s@medfarmu.ru", groups=frozenset({"Sales_department_head", "All"}))
head = apply_ad_fixes(head)
check("группа «…_head» даёт роль руководителя отдела",
      portal_role_for(head, db) == Role.DEPT_HEAD, portal_role_for(head, db))
plain = apply_ad_fixes(AdUser(username="ivanov.i", full_name="Иванов Неизвестный Справочнику",
                              email="ivanov.i@medfarmu.ru", groups=frozenset({"All", "Sales_department"})))
check("рядовой сотрудник отдела руководителем не становится",
      portal_role_for(plain, db) == Role.EMPLOYEE, portal_role_for(plain, db))
settings.MFO_SSO_ROLE_MAP, settings.AD_LOGIN_OVERRIDES = _saved_map, _saved_over

print("=== Без почты нельзя создать заявку ===")
from fastapi import HTTPException as _HTTPExc
from app.api.requests import create_request
from app.schemas.schemas import RequestCreateIn
from datetime import date, timedelta

nomail_user = ad_get_or_create(db, AdUser(username="nomail.user", full_name="Безпочты Иван", email=None))
d1 = date.today() + timedelta(days=5)
payload = RequestCreateIn(employee_name="Безпочты Иван", destination_country="Россия",
                          destination_city="Казань", date_start=d1, date_end=d1 + timedelta(days=2),
                          purpose="Решение рабочих вопросов")
try:
    create_request(payload, db, nomail_user)
    check("без почты создать заявку нельзя", False, "заявка создалась!")
except _HTTPExc as e:
    check("без почты создать заявку нельзя (422)", e.status_code == 422, e.detail)
db.rollback()

db.close()
print(f"\nИтого: {ok} OK, {fail} FAIL")
sys.exit(1 if fail else 0)
