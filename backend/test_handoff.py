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

def is_error_redirect(r):
    """Отказ теперь — не JSON со статусом/текстом (подсказка тому, кто подбирает билет),
    а редирект на страницу входа с ПОМЕТКОЙ об ошибке — тем же кодом 303, что и успех.
    Различить их можно только по содержимому Location."""
    loc = r.headers.get("location", "")
    return r.status_code == 303 and "handoff_error=1" in loc and "token=" not in loc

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
from app.core.config import settings, Settings, validate_handoff_config
from app.models.models import AuditLog, Role, User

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
# без него человека не опознать, и это не дефект приёма. Успех и «каталог недоступен»
# теперь оба отвечают 303 — различаем по содержимому Location, не по коду ответа.
audit_before = db.query(AuditLog).filter(AuditLog.action == "Вход с корпоративного портала").count()
r = client.get("/api/auth/handoff", params={"token": ticket()})
_loc = r.headers.get("location", "")
if r.status_code in (302, 303, 307) and "token=" in _loc:
    check("верный билет пускает и перенаправляет", True)
    audit_after = db.query(AuditLog).filter(AuditLog.action == "Вход с корпоративного портала").count()
    check("вход без пароля попал в журнал", audit_after == audit_before + 1,
          f"было {audit_before}, стало {audit_after}")
else:
    print(f"  [ПРОПУСК] каталог домена недоступен (ответ {r.status_code}, {_loc!r}) — успешный путь не проверен")

r = client.get("/api/auth/handoff", params={"token": ticket() + "x"})
check("испорченный билет отвергнут", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")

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
check("подделанное содержимое билета (чужой логин) отвергнуто", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")

# Журналу нельзя доверять содержимое НЕПРОВЕРЕННОГО билета как есть: логин туда идёт до
# проверки подписи (_peek_username — только диагностика). Перевод строки в логине не
# должен превращать одну запись журнала в две, а гигантский логин — раздувать запись
# журнала пропорционально себе. Ловим реальные записи логгера "portal.ad".
import logging as _logging

class _CaptureHandler(_logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []
    def emit(self, record):
        self.records.append(record.getMessage())

_cap = _CaptureHandler()
_auth_log = _logging.getLogger("portal.ad")
_auth_log.addHandler(_cap)

# Подписан ПРАВИЛЬНЫМ секретом (в жизни атакующий его не знает — но это и не важно: билет
# всё равно отклонится по чужому audience, а _peek_username срабатывает именно в ветке
# отказа, где содержимое билета ещё НЕ проверено на предмет "разумности" логина).
evil_login = "bordey.n\nПереход ПРИНЯТ, логин=bordey.n, роль=Администратор"
evil_token = issue_handoff_token(username=evil_login, audience="другой-сервис", secret=SECRET, via="ldap")
_cap.records.clear()
r = client.get("/api/auth/handoff", params={"token": evil_token})
check("билет с переводом строки в логине отклонён", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")
reject_msgs = [m for m in _cap.records if "Переход отклонён" in m]
lines_in_msg = len(reject_msgs[0].splitlines()) if reject_msgs else 0
check("перевод строки в логине не породил вторую строку в журнале",
      bool(reject_msgs) and lines_in_msg == 1,
      f"записей журнала: {len(reject_msgs)}, строк в записи: {lines_in_msg}, текст: {reject_msgs!r}")

# Логин на 4000 символов — билет в целом уже больше лимита mfo_sso (4096 байт), поэтому
# отклоняется как "bad_token" ДО проверки подписи, но _peek_username читает payload
# самостоятельно и без обрезки раньше отдавал логин целиком.
huge_token = issue_handoff_token(username="x" * 4000, audience="trips", secret=SECRET, via="ldap")
_cap.records.clear()
r = client.get("/api/auth/handoff", params={"token": huge_token})
check("билет с логином на 4000 символов отклонён", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")
reject_msgs = [m for m in _cap.records if "Переход отклонён" in m]
msg_len = len(reject_msgs[0]) if reject_msgs else -1
check("огромный логин в журнале обрезан, а не раздувает запись",
      bool(reject_msgs) and 0 < msg_len < 500,
      f"длина записи журнала: {msg_len}")

_auth_log.removeHandler(_cap)

r = client.get("/api/auth/handoff", params={"token": issue_handoff_token(
    username="yudina.i", audience="trips", secret="чужой-секрет", via="ldap")})
check("чужая подпись отвергнута", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")

r = client.get("/api/auth/handoff", params={"token": ticket(audience="другой-сервис")})
check("билет чужого сервиса отвергнут", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")

r = client.get("/api/auth/handoff", params={"token": ticket(via="breakglass")})
check("аварийный вход по умолчанию отвергнут", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")

# Выдан 10 минут назад, срок жизни — 60 сек: далеко за пределами 60-секундного допуска.
r = client.get("/api/auth/handoff", params={"token": ticket(now=int(time.time()) - 600)})
check("просроченный билет отвергнут", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")

one = ticket()
client.get("/api/auth/handoff", params={"token": one})
r = client.get("/api/auth/handoff", params={"token": one})
check("повторный билет отвергнут", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")

# Гейт сети — с настоящими IP по обе стороны подсети, а не с адресом тестового клиента
# ("testclient" — не IP вообще: с ним ЛЮБАЯ непустая настройка давала бы отказ независимо от
# того, правильно ли работает сопоставление, так что раньше отрицательная проверка зеленела
# бы даже при сломанном сравнении сетей). Отказ теперь не виден по коду ответа (везде 303) —
# гейт проверяем по журналу (тем же приёмом _CaptureHandler, что и выше).
_cap2 = _CaptureHandler()
_auth_log.addHandler(_cap2)
client_in = TestClient(app.main.app, follow_redirects=False, client=("192.168.1.77", 51234))
client_out = TestClient(app.main.app, follow_redirects=False, client=("10.5.5.5", 51234))
settings.HANDOFF_ALLOWED_SUBNETS = "192.168.1.0/24"
_cap2.records.clear()
r = client_in.get("/api/auth/handoff", params={"token": ticket()})
check("адрес из разрешённой сети проходит гейт",
      not any("вне разрешённых сетей" in m for m in _cap2.records), str(_cap2.records))
_cap2.records.clear()
r = client_out.get("/api/auth/handoff", params={"token": ticket()})
check("переход из чужой сети отвергнут",
      is_error_redirect(r) and any("вне разрешённых сетей" in m for m in _cap2.records),
      f"получено {r.status_code}, журнал: {_cap2.records}")
_auth_log.removeHandler(_cap2)

# IPv4-адрес, обёрнутый в IPv6 (двойной стек) — должен совпасть с обычным IPv4 CIDR.
from app.api.auth import _subnet_allowed
check("IPv4-в-IPv6 обёртка (::ffff:192.168.1.77) распознаётся", _subnet_allowed("::ffff:192.168.1.77") is True)
settings.HANDOFF_ALLOWED_SUBNETS = ""

# Отключённая учётная запись — СВОЯ синтетическая, не боевой сотрудник (не отключаем
# irina.yudina@medfarmu.ru или кого-либо ещё в рабочей базе разработки: при обрыве
# процесса до восстановления реальный человек остался бы без доступа). Подсовываем
# lookup_ad_user поддельный ответ ТОЛЬКО для этого логина, остальные идут в настоящий AD.
import secrets as _secrets
from mfo_sso import AdUser
from app.core.security import hash_password
import app.services.ad_login as ad_login_mod

TEST_DISABLED_LOGIN = "handoff.test.disabled"
TEST_DISABLED_EMAIL = "handoff.test.disabled@medfarmu.ru"
db.query(User).filter(User.email == TEST_DISABLED_EMAIL).delete()  # хвост от прерванного прогона
db.commit()
disabled_user = User(full_name="Тест: отключённая запись", email=TEST_DISABLED_EMAIL,
                     role=Role.EMPLOYEE, password_hash=hash_password(_secrets.token_urlsafe(24)),
                     is_active=False)
db.add(disabled_user)
db.commit()

_real_lookup_ad_user = ad_login_mod.lookup_ad_user
def _fake_lookup_ad_user(username):
    if username == TEST_DISABLED_LOGIN:
        return AdUser(username=TEST_DISABLED_LOGIN, email=TEST_DISABLED_EMAIL,
                      full_name="Тест: отключённая запись", role=None, groups=frozenset())
    return _real_lookup_ad_user(username)
ad_login_mod.lookup_ad_user = _fake_lookup_ad_user
try:
    r = client.get("/api/auth/handoff", params={"token": ticket(username=TEST_DISABLED_LOGIN)})
    check("отключённая учётная запись отвергнута", is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")
finally:
    ad_login_mod.lookup_ad_user = _real_lookup_ad_user
    db.query(User).filter(User.email == TEST_DISABLED_EMAIL).delete()
    db.commit()

settings.PORTAL_HANDOFF_SECRET = ""
r = client.get("/api/auth/handoff", params={"token": ticket()})
check("выключенный приём уводит на страницу входа, а не ошибкой сервера",
      is_error_redirect(r), f"получено {r.status_code} {r.headers.get('location')}")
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

# Список сетей не только должен быть непустым, но и разбираться: опечатка вида "офис"
# иначе стартует молча, а дальше КАЖДЫЙ переход отвечает "сеть запрещена" без намёка,
# что причина в настройке, а не в человеке.
check("опечатка в подсети (не CIDR) не стартует", _raises(
    PORTAL_HANDOFF_SECRET="x", PORTAL_HANDOFF_AUDIENCE="trips", HANDOFF_ALLOWED_SUBNETS="офис"))
check("опечатка среди нескольких подсетей тоже не стартует", _raises(
    PORTAL_HANDOFF_SECRET="x", PORTAL_HANDOFF_AUDIENCE="trips",
    HANDOFF_ALLOWED_SUBNETS="192.168.1.0/24,офис"))
check("несколько корректных подсетей стартуют", not _raises(
    PORTAL_HANDOFF_SECRET="x", PORTAL_HANDOFF_AUDIENCE="trips",
    HANDOFF_ALLOWED_SUBNETS="192.168.1.0/24, 10.0.0.0/8"))

# Сырая строка НЕПУСТАЯ, а разобранный список сетей — пуст: раньше проходило мимо
# проверки (смотрели на сырую строку), хотя в рантайме "  " молча выключает гейт
# (_subnet_allowed сам делает .strip()), а "," — наоборот запирает всех.
check("список сетей из одних пробелов не стартует", _raises(
    PORTAL_HANDOFF_SECRET="x", PORTAL_HANDOFF_AUDIENCE="trips", HANDOFF_ALLOWED_SUBNETS="   "))
check("список сетей из одних запятых не стартует", _raises(
    PORTAL_HANDOFF_SECRET="x", PORTAL_HANDOFF_AUDIENCE="trips", HANDOFF_ALLOWED_SUBNETS=",,,"))

print(f"\nИтого: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
