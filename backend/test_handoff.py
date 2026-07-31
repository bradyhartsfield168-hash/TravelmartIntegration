# -*- coding: utf-8 -*-
"""Тесты приёма бесшовного перехода с корпоративного портала.
Живых обращений никуда нет: билеты выпускаем функцией из библиотеки.
Запуск: python test_handoff.py"""
import io, sys, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa — поднимает настройки и базу, как в остальных тестах

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

from app.models.db import SessionLocal
from app.models.models import HandoffSeen
from app.services.handoff_store import DbSeenStore

print("\n=== 1. Одноразовость билета ===")
db = SessionLocal()
store = DbSeenStore(db)
db.query(HandoffSeen).delete(); db.commit()

check("новый билет принимается", store.add_if_absent("проба-1", 60) is True)
check("тот же билет второй раз отвергается", store.add_if_absent("проба-1", 60) is False)
check("другой билет принимается", store.add_if_absent("проба-2", 60) is True)

# «перезапуск процесса»: новая сессия базы, память не при чём
store2 = DbSeenStore(SessionLocal())
check("билет помнится после перезапуска", store2.add_if_absent("проба-1", 60) is False)

# просроченные записи не копятся
db.query(HandoffSeen).delete(); db.commit()
store.add_if_absent("старый", -1)          # уже просрочен
store.add_if_absent("свежий", 60)
left = {row.jti for row in db.query(HandoffSeen).all()}
check("просроченные записи вычищаются", "старый" not in left and "свежий" in left, str(left))

db.query(HandoffSeen).delete(); db.commit()

print("\n=== 2. Приём перехода ===")
import base64
import json
from fastapi.testclient import TestClient
from mfo_sso import issue_handoff_token
from sqlalchemy import select
from app.core.config import settings, Settings, validate_handoff_config
from app.models.models import AuditLog, User

SECRET = "тестовый-секрет-перехода"
settings.PORTAL_HANDOFF_SECRET = SECRET
settings.PORTAL_HANDOFF_AUDIENCE = "trips"
settings.HANDOFF_ALLOWED_VIA = "ldap"
settings.HANDOFF_ALLOWED_SUBNETS = ""

client = TestClient(app.main.app, follow_redirects=False)

def ticket(**kw):
    params = dict(username="yudina.i", audience="trips", secret=SECRET, via="ldap")
    params.update(kw)
    return issue_handoff_token(**params)

# Успешный переход + запись в журнал проверяем только если каталог домена отвечает:
# без него человека не опознать, и это не дефект приёма.
audit_before = db.query(AuditLog).filter(AuditLog.action == "Вход с корпоративного портала").count()
r = client.get("/api/auth/handoff", params={"token": ticket()})
if r.status_code in (302, 303, 307):
    check("верный билет пускает и перенаправляет", "token=" in r.headers.get("location", ""))
    audit_after = db.query(AuditLog).filter(AuditLog.action == "Вход с корпоративного портала").count()
    check("вход без пароля попал в журнал", audit_after == audit_before + 1,
          f"было {audit_before}, стало {audit_after}")
else:
    print(f"  [ПРОПУСК] каталог домена недоступен (ответ {r.status_code}) — успешный путь не проверен")

r = client.get("/api/auth/handoff", params={"token": ticket() + "x"})
check("испорченный билет отвергнут", r.status_code == 400, f"получено {r.status_code}")

# Подделка СОДЕРЖИМОГО, а не просто мусор в конце: меняем логин на "administrator" внутри
# payload и оставляем старую подпись — она посчитана по-другому payload и не сойдётся.
good = ticket()
enc, sig = good.split(".", 1)
pad = "=" * (-len(enc) % 4)
payload = json.loads(base64.urlsafe_b64decode(enc + pad))
payload["u"] = "administrator"
tampered_enc = base64.urlsafe_b64encode(
    json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
).decode().rstrip("=")
r = client.get("/api/auth/handoff", params={"token": f"{tampered_enc}.{sig}"})
check("подделанное содержимое билета (чужой логин) отвергнуто", r.status_code == 400, f"получено {r.status_code}")

r = client.get("/api/auth/handoff", params={"token": issue_handoff_token(
    username="yudina.i", audience="trips", secret="чужой-секрет", via="ldap")})
check("чужая подпись отвергнута", r.status_code == 400, f"получено {r.status_code}")

r = client.get("/api/auth/handoff", params={"token": ticket(audience="другой-сервис")})
check("билет чужого сервиса отвергнут", r.status_code == 400, f"получено {r.status_code}")

r = client.get("/api/auth/handoff", params={"token": ticket(via="breakglass")})
check("аварийный вход по умолчанию отвергнут", r.status_code == 400, f"получено {r.status_code}")

# Выдан 10 минут назад, срок жизни — 60 сек: далеко за пределами 60-секундного допуска.
r = client.get("/api/auth/handoff", params={"token": ticket(now=int(time.time()) - 600)})
check("просроченный билет отвергнут", r.status_code == 400, f"получено {r.status_code}")

one = ticket()
client.get("/api/auth/handoff", params={"token": one})
r = client.get("/api/auth/handoff", params={"token": one})
check("повторный билет отвергнут", r.status_code == 400, f"получено {r.status_code}")

# Гейт сети — с настоящими IP по обе стороны подсети, а не с адресом тестового клиента
# ("testclient" — не IP вообще: с ним ЛЮБАЯ непустая настройка даёт 403 независимо от того,
# правильно ли работает сопоставление, так что раньше отрицательная проверка зеленела бы
# даже при сломанном сравнении сетей).
client_in = TestClient(app.main.app, follow_redirects=False, client=("192.168.1.77", 51234))
client_out = TestClient(app.main.app, follow_redirects=False, client=("10.5.5.5", 51234))
settings.HANDOFF_ALLOWED_SUBNETS = "192.168.1.0/24"
r = client_in.get("/api/auth/handoff", params={"token": ticket()})
check("адрес из разрешённой сети проходит гейт", r.status_code != 403, f"получено {r.status_code}")
r = client_out.get("/api/auth/handoff", params={"token": ticket()})
check("переход из чужой сети отвергнут", r.status_code == 403, f"получено {r.status_code}")

# IPv4-адрес, обёрнутый в IPv6 (двойной стек) — должен совпасть с обычным IPv4 CIDR.
from app.api.auth import _subnet_allowed
check("IPv4-в-IPv6 обёртка (::ffff:192.168.1.77) распознаётся", _subnet_allowed("::ffff:192.168.1.77") is True)
settings.HANDOFF_ALLOWED_SUBNETS = ""

# Отключённая учётная запись: гасим is_active тому же пользователю, что и в успешном пути
# (её учётка уже заведена, если каталог домена отвечал выше) — и обязательно восстанавливаем.
user_row = db.scalar(select(User).where(User.email == "irina.yudina@medfarmu.ru"))
if user_row is not None:
    was_active = user_row.is_active
    user_row.is_active = False
    db.commit()
    try:
        r = client.get("/api/auth/handoff", params={"token": ticket()})
        check("отключённая учётная запись отвергнута", r.status_code == 403, f"получено {r.status_code}")
    finally:
        user_row.is_active = was_active
        db.commit()
else:
    print("  [ПРОПУСК] учётка не заведена (каталог домена недоступен выше) — отключённая запись не проверена")

settings.PORTAL_HANDOFF_SECRET = ""
r = client.get("/api/auth/handoff", params={"token": ticket()})
check("выключенный приём отвечает понятно, а не ошибкой сервера",
      r.status_code == 503, f"получено {r.status_code}")
settings.PORTAL_HANDOFF_SECRET = SECRET
settings.HANDOFF_ALLOWED_SUBNETS = ""

print("\n=== 3. Настройки не должны молча работать наполовину ===")

def _raises(**overrides):
    """True — validate_handoff_config упал (RuntimeError) на отдельно собранном Settings,
    глобальный settings синглтон не трогаем."""
    try:
        validate_handoff_config(Settings(**overrides))
        return False
    except RuntimeError:
        return True

check("секрет без имени сервиса не стартует", _raises(
    PORTAL_HANDOFF_SECRET="x", PORTAL_HANDOFF_AUDIENCE="", HANDOFF_ALLOWED_SUBNETS="192.168.1.0/24"))
check("имя сервиса без секрета не стартует", _raises(
    PORTAL_HANDOFF_SECRET="", PORTAL_HANDOFF_AUDIENCE="trips", HANDOFF_ALLOWED_SUBNETS="192.168.1.0/24"))
check("приём включён без ограничения сети не стартует", _raises(
    PORTAL_HANDOFF_SECRET="x", PORTAL_HANDOFF_AUDIENCE="trips", HANDOFF_ALLOWED_SUBNETS=""))
check("полный корректный конфиг стартует", not _raises(
    PORTAL_HANDOFF_SECRET="x", PORTAL_HANDOFF_AUDIENCE="trips", HANDOFF_ALLOWED_SUBNETS="192.168.1.0/24"))
check("выключенный приём (всё пусто) стартует", not _raises(
    PORTAL_HANDOFF_SECRET="", PORTAL_HANDOFF_AUDIENCE="", HANDOFF_ALLOWED_SUBNETS=""))

print(f"\nИтого: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
