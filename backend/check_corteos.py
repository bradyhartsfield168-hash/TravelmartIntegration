"""Проверка связи с демо-средой Демлинка (платформа Corteos) — ничего не создаёт.

Что делает:
1. Стучится в три адреса демо-среды и читает их машинное описание (WSDL) —
   так проверяется, что с нашего сервера туда вообще есть сеть.
2. Если в .env заданы CORTEOS_LOGIN и CORTEOS_PASSWORD — пробует получить токен
   (метод Login). Это единственное, чего сейчас не хватает: адреса открыты, учётки нет.

Запуск (из папки backend):
    .venv\\Scripts\\python.exe check_corteos.py
"""
import re
import urllib.request
from datetime import datetime, timedelta

# Учётку берём оттуда же, откуда её берёт сам портал — из backend/.env через настройки.
# Переменные окружения процесса тут не помогут: в .env вписывают, а в окружение оно не попадает.
from app.core.config import settings

# Адреса взяты из самих WSDL демо-среды (docs/corteos_wsdl/), не из переписки.
AUTH = "https://stage1.corteos.ru/XmlGate/V3/Authorization.asmx"
SSO = "http://test.sso.corteos.ru/XmlGate/DataService.asmx"
ENDCUSTOMER = "https://stage1.corteos.ru/XmlGate/EndCustomer/EndCustomerAPI.asmx"

def _fetch(url: str, body: bytes | None = None, action: str = "") -> str:
    # Проверка сертификата штатная: адреса партнёра её проходят (проверено 30.07).
    headers = {"Content-Type": "text/xml; charset=utf-8"}
    if action:
        headers["SOAPAction"] = action
    req = urllib.request.Request(url, data=body, headers=headers)
    return urllib.request.urlopen(req, timeout=20).read().decode("utf-8")


def check(name: str, url: str) -> bool:
    try:
        wsdl = _fetch(url + "?WSDL")
    except Exception as exc:                       # сети нет, адрес сменился, блокировка
        print(f"❌ {name}: {type(exc).__name__}: {exc}")
        return False
    ops = sorted(set(re.findall(r'<wsdl:operation name="([^"]+)"', wsdl)))
    print(f"✅ {name}: отвечает, методов {len(ops)} — {', '.join(ops)}")
    return True


print("Демо-среда Демлинка (Corteos):\n")
ok = all([check("Авторизация ", AUTH), check("SSO          ", SSO), check("Заказы       ", ENDCUSTOMER)])

login, password = settings.CORTEOS_LOGIN, settings.CORTEOS_PASSWORD
if not login or not password:
    print("\n⚠️  CORTEOS_LOGIN / CORTEOS_PASSWORD в .env не заданы — вход не проверялся.")
    print("   Это и есть то единственное, чего ждём от Демлинка: учётка к демо-среде.")
    raise SystemExit(0 if ok else 1)

valid_until = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
envelope = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <Login xmlns="http://corteos.ru">
      <Email>{login}</Email>
      <Password>{password}</Password>
      <validityDate>{valid_until}</validityDate>
    </Login>
  </soap:Body>
</soap:Envelope>""".encode("utf-8")

try:
    answer = _fetch(AUTH, envelope, action="http://corteos.ru/Login")
except Exception as exc:
    print(f"\n❌ Вход не удался: {type(exc).__name__}: {exc}")
    raise SystemExit(1)

token = re.search(r"<TokenValue>([^<]+)</TokenValue>", answer)
if token:
    until = re.search(r"<DateValid>([^<]+)</DateValid>", answer)
    print(f"\n✅ Токен получен: {token.group(1)}, действует до {until.group(1) if until else '?'}")
else:
    print(f"\n❌ Токена в ответе нет. Ответ целиком:\n{answer[:800]}")
    raise SystemExit(1)
