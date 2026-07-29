# -*- coding: utf-8 -*-
"""Вход через AD: раскладка ролей и почта. Живой каталог НЕ нужен — данные поддельные.
Запуск: python test_ad_login.py"""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  (миграции + сиды при импорте)
from mfo_sso import AdUser, Config
from app.models.db import SessionLocal
from app.models.models import Role
from app.services.ad_login import portal_role_for, email_key, has_real_email, resolve_ad_role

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

director = AdUser(username="bordey.n", full_name="Бордей Николай",
                  email="nikolay.bordey@medfarmu.ru", role=Role.DIRECTOR, groups=frozenset({"Директора"}))
check("группа выигрывает у справочника", portal_role_for(director, db) == Role.DIRECTOR)

print("=== Почта ===")
check("почта из AD", email_key(staff) == "ivanov@medfarmu.ru")
nomail = AdUser(username="petrov.p", full_name="Петров Пётр", email=None)
check("нет почты → ключом логин", email_key(nomail) == "petrov.p")
check("логин не считается почтой", has_real_email("petrov.p") is False)
check("адрес считается почтой", has_real_email("ivanov@medfarmu.ru") is True)

db.close()
print(f"\nИтого: {ok} OK, {fail} FAIL")
sys.exit(1 if fail else 0)
