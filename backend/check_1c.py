"""Проверка связи с 1С:ЗУП — ничего не создаёт и не меняет.

Шлёт в 1С операцию «diag» (только чтение: возвращает имена полей документа
«Командировка») настройками из .env. Так проверяются разом: адрес базы, путь
метода, логин с паролем и то, что расширение загружено и опубликовано.

Запуск (из папки backend):
    .venv\\Scripts\\python.exe check_1c.py
"""
from app.core.config import settings
from app.integrations.onec_zup import _post

print(f"База:  {settings.ONEC_BASE_URL}{settings.ONEC_TRIPS_PATH}")
print(f"Логин: {settings.ONEC_USER}")

if not settings.ONEC_ENABLED:
    print("\n⚠️  ONEC_ENABLED=false — портал документы в 1С не создаёт (заглушка).")

try:
    data = _post({"op": "diag"})
except Exception as exc:                       # сеть, 404, 401, неверный ответ
    print(f"\n❌ СВЯЗИ НЕТ: {type(exc).__name__}: {exc}")
    print("   404 — неверен путь ONEC_TRIPS_PATH (нужен /hs/trips/create) или база "
          "опубликована без галочки «HTTP-сервисы расширений».")
    print("   401 — неверны ONEC_USER / ONEC_PASSWORD.")
    raise SystemExit(1)

names = [a.split(" | ")[0] for a in data.get("attributes", [])]
print(f"\n✅ Связь есть. Документ «Командировка»: {len(names)} реквизитов.")

# Поля, без которых наш модуль не соберёт документ. Если какого-то нет —
# в этой базе он называется иначе, и заполнение молча пропустится.
for field in ("Организация", "Сотрудник", "ДатаНачала", "ДатаОкончания",
              "МестоНазначения", "ПорядокВыплаты", "ДокументРассчитан", "Рассчитал"):
    print(f"   {'✅' if field in names else '❌ НЕТ'} {field}")
