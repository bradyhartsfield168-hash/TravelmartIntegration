# Раздел «Администрирование» — план работ

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** дать администратору один раздел портала, где видно состояние системы, можно сменить роль человека и переключить безопасные настройки — без правки `.env` и без перезапуска.

**Architecture:** настройки переезжают в уже существующую таблицу `settings` по правилу «есть строка в базе → берём её, нет → берём из `.env`». Правило живёт в одном модуле `services/appsettings.py`, и пять мест чтения переводятся на него. Учётные записи получают столбец «последний вход». Новые эндпоинты добавляются в существующий `api/admin.py`. В интерфейсе пункт меню «Журнал» заменяется на «Администрирование» — рамку с вкладками, как уже сделано в «Справочнике».

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2 (`Mapped`/`mapped_column`), SQLite, pydantic v2; React 19 + TypeScript + Ant Design 6, react-router-dom 7, axios, dayjs.

**Спека:** `docs/superpowers/specs/2026-08-03-admin-panel-design.md`.

## Global Constraints

- Комментарии в коде и тексты интерфейса — **на русском**.
- Тесты — **отдельные скрипты со счётчиком OK/FAIL, не pytest**. Новый скрипт: `backend/test_admin_panel.py`.
- Запуск тестов (обязателен `PYTHONIOENCODING=utf-8`, иначе падает на символах `→` и `₽`):
  ```powershell
  Set-Location C:\TravelmartIntegration\backend
  $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
  & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_admin_panel.py
  ```
- Правка интерфейса не видна, пока не выполнен `cd frontend; npm run build` — сервер отдаёт собранную папку `frontend/dist`, а не исходники.
- Перезапуск портала делает только владелец. Для своих проверок поднимать сервер на свободном порту (8123/8124).
- Сборка падает на неиспользуемом импорте (`noUnusedLocals` в `tsconfig`) — убирая элемент из разметки, убирайте и импорт.
- Всплывающие сообщения — ТОЛЬКО через `AntdApp.useApp()` (`const { message } = AntdApp.useApp()`), статический `message` из antd не получает тему.
- **Ветка работы: `feature/admin-panel` от `feature/ad-sso`.** Работа по лимитам завершена и влита в `feature/ad-sso` (коммит «merge: справочник с вкладками и редактируемые лимиты»), сама ветка `feature/limits-editing` удалена — таблица `settings` и настройка `LIMITS_EDITORS` уже на месте.
- Коммит на задачу, тексты коммитов на русском.
- Ничего из перечисленного в спеке разделом «Что НЕ входит» не делать: ни заведения учётных записей, ни паролей, ни переключателей домена и фоновых опросов, ни кнопки перезапуска.

## Карта файлов

**Создаются:**

| Файл | За что отвечает |
|---|---|
| `backend/app/services/appsettings.py` | правило «база поверх `.env`», белый список редактируемых настроек, проверка значений |
| `backend/test_admin_panel.py` | тест раздела целиком |
| `frontend/src/pages/AdminPage.tsx` | рамка раздела: заголовок + вкладки, выбранная живёт в адресе |
| `frontend/src/pages/AdminHealthTab.tsx` | вкладка «Состояние» |
| `frontend/src/pages/AdminUsersTab.tsx` | вкладка «Люди» |
| `frontend/src/pages/AdminSettingsTab.tsx` | вкладка «Настройки» |
| `frontend/src/pages/JournalTab.tsx` | одна таблица журнала (действия ИЛИ письма) — вместо страницы `JournalPage.tsx` |

**Изменяются:** `backend/app/models/models.py` (столбец `last_login_at`), `backend/app/main.py` (мини-миграция столбца), `backend/app/api/auth.py` (отметка входа), `backend/app/api/admin.py` (новые эндпоинты), `backend/app/integrations/onec_zup.py` (проверка связи), `backend/app/services/notify.py`, `backend/app/services/booking_finalize.py`, `backend/app/services/limits.py`, `backend/app/api/limits.py` (переезд чтения настроек), `frontend/src/App.tsx`, `frontend/src/menu.ts`.

**Удаляется:** `frontend/src/pages/JournalPage.tsx` (её содержимое переезжает в `JournalTab.tsx` и `AdminPage.tsx`).

---

### Task 0: Ветка и зелёный старт

- [ ] **Шаг 1: убедиться, что работа-предшественник на месте**

```bash
cd /c/TravelmartIntegration
git checkout feature/ad-sso
grep -n "LIMITS_EDITORS" backend/app/core/config.py
grep -n "class Setting" backend/app/models/models.py
```

Ожидается: обе строки находятся. Если нет — **остановиться**: без таблицы `settings` и настройки `LIMITS_EDITORS` эта работа не соберётся.

- [ ] **Шаг 2: создать ветку**

```bash
git checkout -b feature/admin-panel
```

- [ ] **Шаг 3: убедиться, что тесты зелёные ДО начала**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
foreach ($t in 'test_limits_edit','test_finalize','test_v40','test_visibility','test_ad_login','test_handoff') {
  Write-Host "== $t"; & '.\.venv\Scripts\python.exe' "$t.py" | Select-Object -Last 1
}
```

Ожидается: у всех шести `FAIL: 0`. Красное — разбираться до начала работы, иначе потом не отличить своё от чужого.

---

### Task 1: Слой настроек «база поверх .env»

**Files:**
- Create: `backend/app/services/appsettings.py`
- Test: `backend/test_admin_panel.py` (создать)

**Interfaces:**
- Consumes: `models.Setting` (таблица `settings` из работы по лимитам), `core.config.settings`.
- Produces: `appsettings.get_str(db, key) -> str`, `appsettings.get_bool(db, key) -> bool`, `appsettings.validate(key, raw) -> str`, `appsettings.EDITABLE: list[Field]`, `appsettings.BY_KEY: dict[str, Field]`, класс `appsettings.Field` с полями `key/title/kind/hint`.

- [ ] **Шаг 1: написать падающий тест**

Создать `backend/test_admin_panel.py`:

```python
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

print(f"\nИТОГО: OK: {ok}, FAIL: {fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
& '.\.venv\Scripts\python.exe' test_admin_panel.py
```

Ожидается: `ImportError: cannot import name 'appsettings' from 'app.services'`.

- [ ] **Шаг 3: написать модуль**

Создать `backend/app/services/appsettings.py`:

```python
"""Настройки, которые можно менять из раздела «Администрирование».

Правило одно: есть строка в таблице settings — берём её; нет строки — берём значение
из .env (объект core.config.settings). Отсюда же и «сброс»: удалить строку — значит
вернуться к тому, что записано в файле.

⚠️ Значения этих настроек читать ТОЛЬКО через функции этого модуля. Обращение к
settings.EMAIL_ENABLED напрямую в обход слоя означает, что переключатель на экране
щёлкает, а поведение не меняется — самая обидная из возможных поломок, потому что
выглядит как работающая.
"""
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import Setting

# Слова, которые считаем за «включено». Значение в базе хранится строкой, потому что
# таблица settings — общая «ключ → значение», отдельного столбца под булево там нет.
TRUE_WORDS = {"1", "true", "yes", "on", "да", "вкл"}


class Field:
    """Описание редактируемой настройки: как показать на экране и как проверить.

    kind: bool · url · email · email_or_empty · emails
    """

    def __init__(self, key: str, title: str, kind: str, hint: str = ""):
        self.key, self.title, self.kind, self.hint = key, title, kind, hint


# Белый список. Ключ совпадает с именем настройки в .env — чтобы не заводить второй
# словарь имён, который рано или поздно разойдётся с первым. Ключа здесь нет —
# эндпоинт сохранения его не примет (защита от «сохраню-ка я сюда SECRET_KEY»).
EDITABLE = [
    Field("EMAIL_ENABLED", "Рассылка писем", "bool",
          "Выключено — письма записываются в журнал заявки, но никуда не уходят."),
    Field("NOTIFY_TEST_REDIRECT", "Тестовый получатель писем", "email_or_empty",
          "Если адрес указан — ВСЕ письма уходят только на него, настоящий получатель "
          "виден в журнале. Для боевой работы поле должно быть пустым."),
    Field("APP_BASE_URL", "Адрес портала для ссылок в письмах", "url",
          "С него начинаются кнопки «Открыть заявку» в письмах."),
    Field("TITUL_EMAIL", "Куда отправлять «Титул»", "email",
          "Адрес бухгалтерской компании."),
    Field("LIMITS_EDITORS", "Кому разрешено править лимиты", "emails",
          "Почты через запятую. Генеральный директор и администраторы правят и без "
          "этого списка."),
]
BY_KEY = {f.key: f for f in EDITABLE}


def get_str(db: Session, key: str) -> str:
    """Строковое значение настройки: из базы, иначе из .env."""
    row = db.get(Setting, key)
    if row is not None:
        return row.value
    return str(getattr(settings, key, "") or "")


def get_bool(db: Session, key: str) -> bool:
    """Выключатель: из базы, иначе из .env."""
    row = db.get(Setting, key)
    if row is not None:
        return row.value.strip().lower() in TRUE_WORDS
    return bool(getattr(settings, key, False))


def validate(key: str, raw: str) -> str:
    """Проверяет значение и приводит его к виду, в котором оно ляжет в базу.

    Возвращает готовую строку либо бросает ValueError с текстом для человека.
    """
    field = BY_KEY.get(key)
    if field is None:
        raise ValueError(f"Настройка «{key}» не меняется через портал — только в файле .env.")

    value = (raw or "").strip()

    if field.kind == "bool":
        return "true" if value.lower() in TRUE_WORDS else "false"

    if field.kind == "url":
        if not value.startswith(("http://", "https://")):
            raise ValueError("Адрес портала должен начинаться с http:// или https://")
        return value.rstrip("/")

    if field.kind == "email":
        if "@" not in value:
            raise ValueError("Нужен почтовый адрес (со знаком @)")
        return value

    if field.kind == "email_or_empty":
        if value and "@" not in value:
            raise ValueError("Нужен почтовый адрес (со знаком @) или пустое поле")
        return value

    if field.kind == "emails":
        parts = [p.strip() for p in value.replace(";", ",").split(",") if p.strip()]
        bad = [p for p in parts if "@" not in p]
        if bad:
            raise ValueError(f"Не похоже на почтовые адреса: {', '.join(bad)}")
        return ", ".join(parts)

    raise ValueError(f"Неизвестный тип настройки: {field.kind}")
```

- [ ] **Шаг 4: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_admin_panel.py
```

Ожидается: `ИТОГО: OK: 15, FAIL: 0`.

- [ ] **Шаг 5: коммит**

```bash
git add backend/app/services/appsettings.py backend/test_admin_panel.py
git commit -m "feat(админ): слой настроек «база поверх .env» с белым списком"
```

---

### Task 2: Пять мест чтения переезжают на слой

**Files:**
- Modify: `backend/app/services/notify.py:59-61`, `:110-114`, `:292-297`
- Modify: `backend/app/services/booking_finalize.py:121`
- Modify: `backend/app/services/limits.py` (функция `can_edit_limits`)
- Modify: `backend/app/api/limits.py` (два вызова `can_edit_limits`)
- Test: `backend/test_admin_panel.py` (дописать блок 3)

**Interfaces:**
- Consumes: `appsettings.get_str`, `appsettings.get_bool` (Task 1).
- Produces: новая подпись `notify.link_to_request(db, request_id) -> str`; новая подпись `limits.can_edit_limits(db, user) -> bool`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_admin_panel.py` перед строкой `print(f"\nИТОГО...")`:

```python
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
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
& '.\.venv\Scripts\python.exe' test_admin_panel.py
```

Ожидается: `TypeError: link_to_request() takes 1 positional argument but 2 were given` (либо более ранний `[FAIL]` на перенаправителе).

- [ ] **Шаг 3: перевести `notify.py`**

Импорт в начале файла (рядом с прочими `from app...`):

```python
from app.services import appsettings
```

Заменить `link_to_request` (строки 59–61):

```python
def link_to_request(db: Session, request_id: int) -> str:
    """Кликабельная ссылка на заявку в нашей программе (для писем).

    Адрес портала берётся через слой настроек: его меняют на экране
    «Администрирование → Настройки», без правки .env и перезапуска.
    """
    return f"{appsettings.get_str(db, 'APP_BASE_URL')}/requests/{request_id}"
```

Единственный вызов (строка 114, внутри `render_request_email`, у неё есть `db`):

```python
    url = link_to_request(db, req.id)
```

Тестовый перенаправитель и выключатель рассылки (строки 292–297):

```python
    # Тестовый режим: все письма перенаправляются на один адрес
    journal_to = to_email
    test_redirect = appsettings.get_str(db, "NOTIFY_TEST_REDIRECT")
    if test_redirect:
        journal_to = f"{test_redirect} (ТЕСТ; настоящий получатель: {to_email})"
        to_email = test_redirect

    if not appsettings.get_bool(db, "EMAIL_ENABLED"):
        status = "запланировано (отправка почты выключена)"
```

В шапке-описании файла (строка 12) поправить: «Настройки — в backend/.env; рассылка, тестовый получатель и адрес портала переопределяются на экране "Администрирование → Настройки"».

- [ ] **Шаг 4: перевести `booking_finalize.py`**

Добавить импорт `from app.services import appsettings` и заменить строку 121:

```python
        plan_email(db, req.id, appsettings.get_str(db, "TITUL_EMAIL"), f"Командировка {trip_type}",
```

- [ ] **Шаг 5: перевести `can_edit_limits`**

В `backend/app/services/limits.py` заменить функцию целиком:

```python
def can_edit_limits(db: Session, user) -> bool:
    """Кто вправе менять нормы: генеральный директор, администратор портала и те,
    кого владелец назвал в настройке LIMITS_EDITORS (сегодня — административный отдел).

    Сессия базы нужна потому, что список правщиков переехал на экран
    «Администрирование → Настройки» и живёт в базе поверх .env.

    Проверка живёт на сервере. Признак, который эндпоинт отдаёт браузеру, — удобство,
    чтобы не рисовать активные поля зря, а не защита.
    """
    from app.core.config import split_list
    from app.models.models import Role
    from app.services import appsettings

    if user is None:
        return False
    if user.role in (Role.DIRECTOR, Role.ADMIN):
        return True
    allowed = {e.lower() for e in split_list(appsettings.get_str(db, "LIMITS_EDITORS"))}
    return (user.email or "").strip().lower() in allowed
```

- [ ] **Шаг 6: поправить вызовы `can_edit_limits`**

```powershell
Select-String -Path C:\TravelmartIntegration\backend\app\*\*.py -Pattern "can_edit_limits\("
```

Ожидается три совпадения: определение в `services/limits.py` и два вызова в `api/limits.py`. Оба вызова привести к виду `can_edit_limits(db, user)`:

```python
        "editable": can_edit_limits(db, user),
```

```python
    if not can_edit_limits(db, user):
```

- [ ] **Шаг 7: тесты должны пройти — и новые, и старые**

```powershell
& '.\.venv\Scripts\python.exe' test_admin_panel.py
& '.\.venv\Scripts\python.exe' test_limits_edit.py
& '.\.venv\Scripts\python.exe' test_finalize.py
```

Ожидается: у всех трёх `FAIL: 0`. `test_limits_edit.py` и `test_finalize.py` — доказательство, что переезд чтения ничего не сломал. Если `test_limits_edit.py` красный на праве правки — там остался вызов `can_edit_limits(user)` без `db`, поправить в тесте тоже.

- [ ] **Шаг 8: коммит**

```bash
git add backend/app/services/notify.py backend/app/services/booking_finalize.py backend/app/services/limits.py backend/app/api/limits.py backend/test_admin_panel.py backend/test_limits_edit.py
git commit -m "feat(админ): почта, «Титул» и право правки лимитов читают настройку через слой"
```

---

### Task 3: Последний вход

**Files:**
- Modify: `backend/app/models/models.py` (класс `User`)
- Modify: `backend/app/main.py` (мини-миграция рядом с прочими `_safe_exec`)
- Modify: `backend/app/api/auth.py` (три двери входа)
- Test: `backend/test_admin_panel.py` (дописать блок 4)

**Interfaces:**
- Produces: столбец `User.last_login_at: datetime | None`, функция `auth._touch_login(db, user) -> None`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_admin_panel.py`:

```python
print("\n--- 4. Последний вход ---")
from app.api.auth import login
from app.schemas.schemas import LoginIn

class _FakeRequest:
    """Заглушка запроса: эндпоинту нужен только адрес обратившегося."""
    client = type("C", (), {"host": "127.0.0.1"})()

director = db.query(User).filter(User.email == "nikolay.bordey@medfarmu.ru").first()
director.last_login_at = None
db.commit()
login(LoginIn(email="nikolay.bordey@medfarmu.ru", password="test123456"), _FakeRequest(), db)
db.refresh(director)
check("после входа записано время последнего входа", director.last_login_at is not None,
      extra=str(director.last_login_at))
```

- [ ] **Шаг 2: убедиться, что тест падает**

```powershell
& '.\.venv\Scripts\python.exe' test_admin_panel.py
```

Ожидается: `AttributeError: 'User' object has no attribute 'last_login_at'`.

- [ ] **Шаг 3: добавить столбец**

В `backend/app/models/models.py`, в класс `User` после `created_at`:

```python
    # Когда человек последний раз входил — колонка на экране «Администрирование → Люди».
    # Пусто = не входил ни разу с тех пор, как учёт ведётся.
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
```

В `backend/app/main.py`, рядом с прочими вызовами `_safe_exec` (мини-миграции для уже существующих баз):

```python
    _safe_exec(_conn, "ALTER TABLE users ADD COLUMN last_login_at DATETIME")
```

- [ ] **Шаг 4: отмечать вход**

В `backend/app/api/auth.py` добавить импорт `from datetime import datetime` (если его ещё нет) и функцию рядом с `_user_out`:

```python
def _touch_login(db: Session, user: User) -> None:
    """Отметка «последний вход» — колонка на экране «Администрирование → Люди».

    Отдельной функцией, потому что дверей входа три (пароль, домен, переход
    с корпоративного портала), и забыть одну из них — значит получить экран,
    который врёт про половину людей.
    """
    user.last_login_at = datetime.utcnow()
    db.commit()
```

Вызвать её **перед каждой выдачей пропуска** — четыре места:

1. в `login`, ветка домена (перед `return TokenOut(...)`, строка ~78);
2. в `login`, ветка локального пароля (перед `return TokenOut(...)`, строка ~87);
3. в `sso_login` (перед `return TokenOut(...)`, строка ~127);
4. в `handoff_login` (перед `return RedirectResponse(...)`, строка ~241).

Во всех четырёх — одна и та же строка:

```python
    _touch_login(db, user)
```

Проверить, что не забыли ни одной:

```powershell
Select-String -Path C:\TravelmartIntegration\backend\app\api\auth.py -Pattern "_touch_login"
```

Ожидается пять совпадений: определение и четыре вызова.

- [ ] **Шаг 5: тесты должны пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_admin_panel.py
& '.\.venv\Scripts\python.exe' test_ad_login.py
& '.\.venv\Scripts\python.exe' test_handoff.py
```

Ожидается: у всех трёх `FAIL: 0`.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/models/models.py backend/app/main.py backend/app/api/auth.py backend/test_admin_panel.py
git commit -m "feat(админ): у учётной записи появилось время последнего входа"
```

---

### Task 4: Эндпоинты — люди и роли

**Files:**
- Modify: `backend/app/api/admin.py`
- Modify: `backend/app/schemas/schemas.py` (в конец)
- Test: `backend/test_admin_panel.py` (дописать блок 5)

**Interfaces:**
- Consumes: `models.User`, `models.Role`, `services.employees.find_employee`, `services.audit.log_action`.
- Produces: `GET /api/admin/users`, `PUT /api/admin/users/{user_id}/role`; схема `RoleIn`; функции `admin.list_users(db, user)`, `admin.change_role(user_id, data, db, user)`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_admin_panel.py`:

```python
print("\n--- 5. Люди и роли ---")
from fastapi import HTTPException
from app.api.admin import list_users, change_role
from app.schemas.schemas import RoleIn
from app.models.models import AuditLog

admin_user = db.query(User).filter(User.role == Role.ADMIN).first()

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
check("последний администратор не может разжаловать сам себя",
      fails(lambda: change_role(admin_user.id, RoleIn(role=Role.EMPLOYEE), db, admin_user), 422))
```

- [ ] **Шаг 2: убедиться, что тест падает**

Ожидается: `ImportError: cannot import name 'list_users' from 'app.api.admin'`.

- [ ] **Шаг 3: схема запроса**

В конец `backend/app/schemas/schemas.py`:

```python
class RoleIn(BaseModel):
    """Новая роль учётной записи (экран «Администрирование → Люди»)."""
    role: str
```

Допустимость самого слова проверяет эндпоинт: список ролей живёт в `models.Role`, и тянуть модели в схемы ради этого не надо.

- [ ] **Шаг 4: эндпоинты**

В `backend/app/api/admin.py` дополнить импорты:

```python
from app.models.models import AuditLog, Notification, User, Role
from app.schemas.schemas import RoleIn
from app.services.audit import log_action
from app.services.employees import find_employee
```

и дописать в конец файла:

```python
@router.get("/users")
def list_users(db: Session = Depends(get_db),
               user: User = Depends(get_current_user)) -> dict:
    """Учётные записи портала для экрана «Люди»."""
    _require_admin(user)
    rows = db.scalars(select(User).order_by(User.full_name)).all()
    return {
        # Список ролей отдаём с сервера, чтобы выпадающий список на экране и проверка
        # здесь не разошлись.
        "roles": [{"value": r, "label": Role.TITLES.get(r, r)} for r in Role.ALL],
        "rows": [{
            "id": u.id, "full_name": u.full_name, "email": u.email,
            "role": u.role, "role_title": Role.TITLES.get(u.role, u.role),
            "is_active": u.is_active,
            "last_login_at": u.last_login_at,
            # Нашлась ли карточка в справочнике 1С. Без неё портал не знает ни отдела,
            # ни категории лимитов — то есть человек не сможет ни согласовать, ни
            # получить проверку лимитов. Показываем это администратору сразу.
            "in_directory": find_employee(db, u.full_name) is not None,
        } for u in rows],
    }


@router.put("/users/{user_id}/role")
def change_role(user_id: int, data: RoleIn, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)) -> dict:
    """Меняет роль учётной записи. Пишет в журнал только настоящее изменение."""
    _require_admin(user)

    if data.role not in Role.ALL:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Неизвестная роль «{data.role}». Допустимо: "
                            + ", ".join(Role.TITLES[r] for r in Role.ALL))

    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Такой учётной записи нет.")

    if target.role == data.role:
        return {"changed": False}

    # Снять с себя последнюю роль администратора — значит запереть раздел от всех:
    # вернуть право можно будет только правкой базы руками.
    if (target.id == user.id and target.role == Role.ADMIN
            and db.scalar(select(func.count(User.id)).where(User.role == Role.ADMIN)) == 1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Вы единственный администратор портала — снять с себя эту роль "
                            "нельзя, иначе раздел «Администрирование» станет недоступен всем. "
                            "Сначала назначьте администратором кого-то ещё.")

    was = Role.TITLES.get(target.role, target.role)
    became = Role.TITLES.get(data.role, data.role)
    target.role = data.role
    log_action(db, "Изменена роль", f"{target.full_name}: {was} → {became}", None, user)
    db.commit()
    return {"changed": True}
```

- [ ] **Шаг 5: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_admin_panel.py
```

Ожидается: `FAIL: 0`.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/api/admin.py backend/app/schemas/schemas.py backend/test_admin_panel.py
git commit -m "feat(админ): список учётных записей и смена роли, каждое изменение — в журнал"
```

---

### Task 5: Эндпоинты — настройки

**Files:**
- Modify: `backend/app/api/admin.py`
- Modify: `backend/app/schemas/schemas.py` (в конец)
- Test: `backend/test_admin_panel.py` (дописать блок 6)

**Interfaces:**
- Consumes: `appsettings.EDITABLE`, `appsettings.BY_KEY`, `appsettings.get_str`, `appsettings.validate`, `models.Setting`.
- Produces: `GET /api/admin/settings`, `PUT /api/admin/settings`; схемы `SettingIn`, `SettingsIn`; функции `admin.get_settings(db, user)`, `admin.save_settings(data, db, user)`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_admin_panel.py`:

```python
print("\n--- 6. Настройки на экране ---")
from app.api.admin import get_settings, save_settings
from app.schemas.schemas import SettingsIn, SettingIn

drop("TITUL_EMAIL"); drop("EMAIL_ENABLED")
view = get_settings(db, admin_user)
check("отданы все редактируемые настройки", len(view["editable"]) == len(appsettings.EDITABLE))
titul = [f for f in view["editable"] if f["key"] == "TITUL_EMAIL"][0]
check("у настройки есть человеческое название и подсказка",
      titul["title"] and titul["hint"])
check("значение без строки в базе помечено как «из файла»", titul["from_env"] is True)
check("нередактируемые выключатели показаны справочно",
      any(f["key"] == "AD_LOGIN_ENABLED" for f in view["readonly"]))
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
```

- [ ] **Шаг 2: убедиться, что тест падает**

Ожидается: `ImportError: cannot import name 'get_settings' from 'app.api.admin'`.

- [ ] **Шаг 3: схемы запроса**

В конец `backend/app/schemas/schemas.py`:

```python
class SettingIn(BaseModel):
    """Одна настройка. value=None означает «сбросить к значению из файла .env»."""
    key: str
    value: str | None = None


class SettingsIn(BaseModel):
    """Вкладка «Настройки» целиком: кнопка «Сохранить» одна, значит и запрос один."""
    items: list[SettingIn]
```

- [ ] **Шаг 4: эндпоинты**

В `backend/app/api/admin.py` дополнить импорты:

```python
from datetime import datetime, timedelta

from app.core.config import settings as cfg
from app.models.models import Setting
from app.schemas.schemas import RoleIn, SettingsIn
from app.services import appsettings
```

и дописать в конец файла:

```python
# Выключатели, которые панель ПОКАЗЫВАЕТ, но менять не даёт. Причины разные, обе
# честные: домен и переход с корпоративного портала одним щелчком запирают в портале
# всех, включая администратора; фоновые опросы поднимаются один раз при старте, и
# переключатель создавал бы ложное впечатление, что изменение подействовало.
READONLY_FLAGS = [
    ("AD_LOGIN_ENABLED", "Вход через домен",
     "Меняется в файле .env — неверное включение запирает вход всем."),
    ("PROXY_SSO_ENABLED", "Вход без пароля через привратник",
     "Меняется в файле .env — неверное включение запирает вход всем."),
    ("ONEC_ENABLED", "Создание командировки в 1С:ЗУП", "Меняется в файле .env."),
    ("MAIL_IMAP_ENABLED", "Чтение почты (билеты)",
     "Меняется в файле .env: фоновое чтение запускается при старте портала."),
    ("CORTEOS_ENABLED", "Обмен с Демлинком",
     "Меняется в файле .env: фоновый опрос запускается при старте портала."),
    ("BACKUP_ENABLED", "Резервное копирование базы",
     "Меняется в файле .env: копирование запускается при старте портала."),
]


@router.get("/settings")
def get_settings(db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)) -> dict:
    """Настройки для экрана: редактируемые — со значениями, прочие — справочно."""
    _require_admin(user)

    editable = []
    for field in appsettings.EDITABLE:
        row = db.get(Setting, field.key)
        editable.append({
            "key": field.key, "title": field.title, "kind": field.kind, "hint": field.hint,
            "value": appsettings.get_str(db, field.key),
            # from_env=True — значение берётся из файла, строки в базе нет. На экране это
            # подписано «из файла», а кнопка «Сбросить» для такой настройки не нужна.
            "from_env": row is None,
            "env_value": str(getattr(cfg, field.key, "") or ""),
            "updated_at": row.updated_at if row else None,
            "updated_by": row.updated_by if row else None,
        })

    return {
        "editable": editable,
        "readonly": [{"key": key, "title": title, "hint": hint,
                      "enabled": bool(getattr(cfg, key, False))}
                     for key, title, hint in READONLY_FLAGS],
    }


@router.put("/settings")
def save_settings(data: SettingsIn, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)) -> dict:
    """Сохраняет настройки. value=None — сброс к значению из файла .env.

    Сначала проверяем ВСЁ, потом сохраняем: наполовину применённые настройки хуже,
    чем неприменённые — по ним уже уйдут письма.
    """
    _require_admin(user)

    prepared = []
    for item in data.items:
        if item.key not in appsettings.BY_KEY:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Настройка «{item.key}» не меняется через портал — "
                                "только в файле .env.")
        if item.value is None:
            prepared.append((item.key, None))
            continue
        try:
            prepared.append((item.key, appsettings.validate(item.key, item.value)))
        except ValueError as exc:
            title = appsettings.BY_KEY[item.key].title
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"«{title}»: {exc}")

    now = datetime.utcnow()
    changes: list[str] = []

    for key, value in prepared:
        title = appsettings.BY_KEY[key].title
        was = appsettings.get_str(db, key)
        row = db.get(Setting, key)

        if value is None:                      # сброс к файлу
            if row is None:
                continue
            db.delete(row)
            became = str(getattr(cfg, key, "") or "")
            if was != became:
                changes.append(f"{title}: {was or 'пусто'} → {became or 'пусто'} (из файла)")
            continue

        if was == value and row is not None:
            continue
        if row is None:
            row = Setting(key=key, value=value)
            db.add(row)
        else:
            row.value = value
        row.updated_at, row.updated_by = now, user.full_name
        if was != value:
            changes.append(f"{title}: {was or 'пусто'} → {value or 'пусто'}")

    for text in changes:
        log_action(db, "Изменена настройка", text, None, user)
    db.commit()
    return {"saved": len(changes), "changes": changes}
```

- [ ] **Шаг 5: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_admin_panel.py
```

Ожидается: `FAIL: 0`.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/api/admin.py backend/app/schemas/schemas.py backend/test_admin_panel.py
git commit -m "feat(админ): чтение и сохранение безопасных настроек без правки .env"
```

---

### Task 6: Эндпоинты — состояние системы

**Files:**
- Modify: `backend/app/integrations/onec_zup.py` (в конец)
- Modify: `backend/app/api/admin.py`
- Test: `backend/test_admin_panel.py` (дописать блок 7)

**Interfaces:**
- Consumes: `models.Notification`, `models.Request`, `models.Stage`, `services.backup._latest_backup_age_hours`, `appsettings.get_bool`, `appsettings.get_str`.
- Produces: `onec_zup.ping_1c() -> dict` (`{ok, detail}`), `GET /api/admin/health`, `POST /api/admin/check-1c`; функции `admin.health(db, user)`, `admin.check_1c(user)`.

- [ ] **Шаг 1: написать падающий тест**

Дописать в `backend/test_admin_panel.py`:

```python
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

put("EMAIL_ENABLED", "true")
check("состояние показывает выключатель из базы, а не из файла",
      health(db, admin_user)["email"]["enabled"] is True)
drop("EMAIL_ENABLED")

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
```

- [ ] **Шаг 2: убедиться, что тест падает**

Ожидается: `ImportError: cannot import name 'health' from 'app.api.admin'`.

- [ ] **Шаг 3: проверка связи с 1С**

В конец `backend/app/integrations/onec_zup.py`:

```python
def ping_1c() -> dict:
    """Жива ли связь с 1С:ЗУП. Возвращает {ok, detail}, никогда не бросает исключение.

    Дёргаем служебную операцию diag расширения: она ничего не создаёт и не меняет,
    только отвечает. Проверка вызывается ТОЛЬКО по кнопке — открытие экрана состояния
    не должно ждать чужой сервер.
    """
    if not settings.ONEC_ENABLED:
        return {"ok": False,
                "detail": "1С не подключена (ONEC_ENABLED=false в файле .env)."}
    try:
        answer = _post({"op": "diag"})
    except Exception as exc:  # noqa: BLE001 — сеть, таймаут, отказ авторизации
        log.warning("Проверка связи с 1С не удалась: %s", exc)
        return {"ok": False, "detail": f"1С не отвечает: {exc.__class__.__name__}: {exc}"}
    return {"ok": True, "detail": f"1С отвечает: {settings.ONEC_BASE_URL}",
            "answer": answer}
```

Если в файле нет объекта `log`, добавить рядом с импортами:

```python
log = logging.getLogger("portal.onec")
```

(и `import logging` в шапку).

- [ ] **Шаг 4: эндпоинты состояния**

В `backend/app/api/admin.py` дополнить импорты:

```python
from app.models.models import Request, Stage
from app.integrations.onec_zup import ping_1c
from app.services.backup import _latest_backup_age_hours
```

и дописать в конец файла:

```python
@router.get("/health")
def health(db: Session = Depends(get_db),
           user: User = Depends(get_current_user)) -> dict:
    """Состояние системы. Считается ТОЛЬКО по своей базе — наружу никто не ходит,
    иначе страница висла бы вместе с чужим сервером."""
    _require_admin(user)

    day_ago = datetime.utcnow() - timedelta(days=1)
    fresh = select(func.count(Notification.id)).where(Notification.created_at >= day_ago)
    total = db.scalar(fresh) or 0
    # «Не получилось» — это и ошибка отправки, и «слать некуда». Запланированные
    # при выключенной рассылке письма ошибкой НЕ считаем: это ожидаемое поведение.
    failed = db.scalar(fresh.where(
        Notification.send_status.like("ошибка%")
        | Notification.send_status.like("не отправлено%"))) or 0

    age = _latest_backup_age_hours()

    stage_rows = db.execute(
        select(Request.stage, func.count(Request.id)).group_by(Request.stage)).all()
    counts = {stage: count for stage, count in stage_rows}

    return {
        "email": {
            "enabled": appsettings.get_bool(db, "EMAIL_ENABLED"),
            "test_redirect": appsettings.get_str(db, "NOTIFY_TEST_REDIRECT"),
            "last_day_total": total,
            "last_day_failed": failed,
        },
        "integrations": [
            {"key": "onec", "title": "1С:ЗУП", "enabled": cfg.ONEC_ENABLED,
             "target": cfg.ONEC_BASE_URL},
            {"key": "ad", "title": "Вход через домен", "enabled": cfg.AD_LOGIN_ENABLED,
             "target": cfg.LDAP_URL},
            {"key": "corteos", "title": "Обмен с Демлинком", "enabled": cfg.CORTEOS_ENABLED,
             "target": cfg.CORTEOS_PORTAL_URL or "адрес кабинета не задан"},
            {"key": "mail_imap", "title": "Чтение почты (билеты)",
             "enabled": cfg.MAIL_IMAP_ENABLED,
             "target": f"{cfg.MAIL_IMAP_USER} на {cfg.MAIL_IMAP_HOST}:{cfg.MAIL_IMAP_PORT}"},
        ],
        "backup": {
            "enabled": cfg.BACKUP_ENABLED,
            "age_hours": round(age, 1) if age is not None else None,
            "interval_hours": cfg.BACKUP_INTERVAL_HOURS,
        },
        "stages": [{"stage": s, "title": Stage.TITLES.get(s, s), "count": counts.get(s, 0)}
                   for s in Stage.ORDER],
    }


@router.post("/check-1c")
def check_1c(user: User = Depends(get_current_user)) -> dict:
    """Живая проверка связи с 1С — только по кнопке."""
    _require_admin(user)
    return ping_1c()
```

- [ ] **Шаг 5: тест должен пройти**

```powershell
& '.\.venv\Scripts\python.exe' test_admin_panel.py
```

Ожидается: `FAIL: 0`.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/api/admin.py backend/app/integrations/onec_zup.py backend/test_admin_panel.py
git commit -m "feat(админ): состояние системы одним запросом и проверка связи с 1С по кнопке"
```

---

### Task 7: Экран — рамка раздела и переезд журнала

**Files:**
- Create: `frontend/src/pages/AdminPage.tsx`
- Create: `frontend/src/pages/JournalTab.tsx`
- Delete: `frontend/src/pages/JournalPage.tsx`
- Modify: `frontend/src/App.tsx:15`, `:146`
- Modify: `frontend/src/menu.ts`

**Interfaces:**
- Consumes: `GET /api/admin/audit`, `GET /api/admin/notifications` (уже существуют).
- Produces: маршрут `/admin`, компоненты `AdminPage`, `JournalTab` (свойство `kind: 'audit' | 'mails'`).

- [ ] **Шаг 1: вынести журнал в одну таблицу**

Создать `frontend/src/pages/JournalTab.tsx`. Это прежняя страница журнала, разобранная на
одну таблицу: раздел «Администрирование» уже имеет вкладки, и вторые вкладки внутри них
были бы двумя рядами закладок подряд.

```tsx
// Одна таблица журнала: действия ИЛИ письма — что просили свойством kind.
// Прежняя страница JournalPage.tsx показывала обе через собственные вкладки;
// теперь вкладки задаёт раздел «Администрирование», а здесь остаётся одна таблица.
import { useEffect, useState } from 'react'
import { Alert, Grid, Table, Typography } from 'antd'
import { Link } from 'react-router-dom'
import dayjs from 'dayjs'
import { api, errorText } from '../api'

interface AuditRow {
  id: number; request_id: number | null; user_name: string | null
  action: string; details: string | null; created_at: string
}
interface MailRow {
  id: number; request_id: number | null; to_email: string
  subject: string; send_status: string; created_at: string
}
type Row = AuditRow & Partial<MailRow>

const PAGE = 200

const requestLink = (id: number | null) =>
  id ? <Link to={`/requests/${id}`}>№{id}</Link> : '—'

const when = (v: string) => dayjs(v).format('DD.MM.YYYY HH:mm')

const auditColumns = [
  { title: 'Когда', dataIndex: 'created_at', width: 150, render: when },
  { title: 'Кто', dataIndex: 'user_name', width: 220, render: (v: string | null) => v ?? '—' },
  { title: 'Действие', dataIndex: 'action', width: 240 },
  { title: 'Детали', dataIndex: 'details', render: (v: string | null) => v ?? '—' },
  { title: 'Заявка', dataIndex: 'request_id', width: 90, render: requestLink },
]

const mailColumns = [
  { title: 'Когда', dataIndex: 'created_at', width: 150, render: when },
  { title: 'Кому', dataIndex: 'to_email', width: 260 },
  { title: 'Тема', dataIndex: 'subject' },
  { title: 'Статус отправки', dataIndex: 'send_status', width: 260 },
  { title: 'Заявка', dataIndex: 'request_id', width: 90, render: requestLink },
]

export default function JournalTab({ kind }: { kind: 'audit' | 'mails' }) {
  const wide = Grid.useBreakpoint().md
  const [rows, setRows] = useState<Row[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    const path = kind === 'audit' ? 'audit' : 'notifications'
    api.get<{ total: number; rows: Row[] }>(`/admin/${path}?limit=${PAGE}`)
      .then(({ data }) => { setRows(data.rows); setTotal(data.total) })
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false))
  }, [kind])

  if (error) return <Alert type="error" showIcon message="Не удалось загрузить журнал" description={error} />

  return (
    <>
      <Table<Row> rowKey="id" size="small" loading={loading} dataSource={rows}
        scroll={wide ? undefined : { x: 'max-content' }}
        columns={kind === 'audit' ? auditColumns : mailColumns}
        pagination={{ pageSize: 50 }} />
      <Typography.Text type="secondary">
        Показаны последние {PAGE} записей из {total}.
      </Typography.Text>
    </>
  )
}
```

- [ ] **Шаг 2: рамка раздела**

Создать `frontend/src/pages/AdminPage.tsx`. Пока с тремя заглушками — вкладки наполняются
в задачах 8–10, но раздел уже открывается и журнал в нём работает.

```tsx
// Раздел «Администрирование»: состояние системы, учётные записи, безопасные настройки
// и журналы. Виден только администратору — сервер отдаёт 403 остальным, пункт меню
// им тоже не показывается.
// Выбранная вкладка живёт в адресе (?tab=users) — чтобы можно было прислать ссылку
// сразу на нужную и чтобы обновление страницы не сбрасывало вкладку.
import { Card, Tabs, Typography } from 'antd'
import { useSearchParams } from 'react-router-dom'
import JournalTab from './JournalTab'

const TABS = ['health', 'users', 'settings', 'audit', 'mails']

export default function AdminPage() {
  const [params, setParams] = useSearchParams()
  const raw = params.get('tab') ?? ''
  const tab = TABS.includes(raw) ? raw : 'health'

  return (
    <>
      <Typography.Title level={4} className="page-title" style={{ marginTop: 0, marginBottom: 16 }}>
        Администрирование
      </Typography.Title>
      <Card>
        <Tabs activeKey={tab} destroyInactiveTabPane
          onChange={(key) => setParams(key === 'health' ? {} : { tab: key })}
          items={[
            { key: 'health', label: 'Состояние', children: <div /> },
            { key: 'users', label: 'Люди', children: <div /> },
            { key: 'settings', label: 'Настройки', children: <div /> },
            { key: 'audit', label: 'Действия', children: <JournalTab kind="audit" /> },
            { key: 'mails', label: 'Письма', children: <JournalTab kind="mails" /> },
          ]} />
      </Card>
    </>
  )
}
```

`destroyInactiveTabPane` здесь не украшение: без него все пять вкладок грузили бы данные
при открытии раздела, в том числе две тяжёлые таблицы журнала.

- [ ] **Шаг 3: маршрут и меню**

В `frontend/src/App.tsx` заменить строку 15:

```tsx
import AdminPage from './pages/AdminPage'
```

и строку 146:

```tsx
          <Route path="/admin" element={<AdminPage />} />
```

В `frontend/src/menu.ts` заменить блок про журнал:

```ts
  // Раздел показывает чужие заявки, адреса и настройки портала — обходит
  // разграничение видимости, поэтому только администратору.
  if (role === 'admin') items.push({ key: '/admin', label: 'Администрирование' })
```

Удалить старую страницу:

```bash
git rm frontend/src/pages/JournalPage.tsx
```

- [ ] **Шаг 4: собрать интерфейс**

```powershell
Set-Location C:\TravelmartIntegration\frontend
npm run build
```

Ожидается: `✓ built in …` без ошибок TypeScript. Ошибка вида «`JournalPage` is declared but
never read» означает, что в `App.tsx` остался старый импорт — убрать.

- [ ] **Шаг 5: проверить в браузере**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONIOENCODING='utf-8'
Start-Process -NoNewWindow '.\.venv\Scripts\python.exe' '-m uvicorn app.main:app --port 8123'
```

Войти администратором и открыть `http://127.0.0.1:8123/admin`. Ожидается: пункт меню
называется «Администрирование», вкладки «Действия» и «Письма» показывают те же таблицы,
что показывал прежний «Журнал»; старый адрес `/journal` уводит на список заявок.
Затем остановить процесс на 8123.

- [ ] **Шаг 6: коммит**

```bash
git add frontend/src/pages/AdminPage.tsx frontend/src/pages/JournalTab.tsx frontend/src/App.tsx frontend/src/menu.ts
git commit -m "feat(интерфейс): раздел «Администрирование» с вкладками, журнал переехал внутрь"
```

---

### Task 8: Экран — вкладка «Люди»

**Files:**
- Create: `frontend/src/pages/AdminUsersTab.tsx`
- Modify: `frontend/src/pages/AdminPage.tsx`

**Interfaces:**
- Consumes: `GET /api/admin/users`, `PUT /api/admin/users/{id}/role` (Task 4).

- [ ] **Шаг 1: написать вкладку**

Создать `frontend/src/pages/AdminUsersTab.tsx`:

```tsx
// Вкладка «Люди»: учётные записи портала. Одно действие — сменить роль.
// Заводить людей и трогать пароли здесь нельзя намеренно: вход уезжает в домен,
// и эти кнопки прожили бы месяц.
import { useEffect, useState } from 'react'
import { Alert, App as AntdApp, Select, Space, Table, Tag, Typography } from 'antd'
import dayjs from 'dayjs'
import { api, errorText } from '../api'

interface Row {
  id: number
  full_name: string
  email: string
  role: string
  role_title: string
  is_active: boolean
  last_login_at: string | null
  in_directory: boolean
}

interface View {
  roles: { value: string; label: string }[]
  rows: Row[]
}

export default function AdminUsersTab() {
  const { message } = AntdApp.useApp()
  const [view, setView] = useState<View | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setLoading(true)
    api.get<View>('/admin/users')
      .then(({ data }) => setView(data))
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false))
  }
  useEffect(load, [])

  const changeRole = (row: Row, role: string) => {
    setSaving(row.id)
    api.put(`/admin/users/${row.id}/role`, { role })
      .then(({ data }) => {
        message.success(data.changed ? `Роль изменена: ${row.full_name}` : 'Роль не изменилась')
        load()
      })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setSaving(null))
  }

  if (error) return <Alert type="error" showIcon message="Не удалось загрузить учётные записи" description={error} />

  const columns = [
    { title: 'ФИО', dataIndex: 'full_name', width: 260 },
    { title: 'Почта', dataIndex: 'email', width: 260 },
    {
      title: 'Роль', width: 220,
      render: (_: unknown, r: Row) => (
        <Select style={{ width: 200 }} value={r.role} loading={saving === r.id}
          options={view?.roles ?? []} onChange={(v) => changeRole(r, v)} />
      ),
    },
    {
      title: 'Последний вход', dataIndex: 'last_login_at', width: 170,
      render: (v: string | null) =>
        v ? dayjs(v).format('DD.MM.YYYY HH:mm')
          : <Typography.Text type="secondary">не входил</Typography.Text>,
    },
    {
      title: 'Карточка в справочнике 1С', width: 200,
      render: (_: unknown, r: Row) => r.in_directory
        ? <Tag color="green">есть</Tag>
        : <Tag color="orange">нет</Tag>,
    },
  ]

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Table<Row> rowKey="id" size="small" loading={loading} dataSource={view?.rows ?? []}
        columns={columns} pagination={false} scroll={{ x: 'max-content' }} />
      <Typography.Text type="secondary">
        Без карточки в справочнике 1С портал не знает отдела человека и его категории
        лимитов — такой сотрудник не сможет ни согласовать заявку, ни получить проверку
        лимитов. Когда включат вход через домен, роль будет пересчитываться из групп
        домена при каждом входе; переживёт это только роль «Администратор».
      </Typography.Text>
    </Space>
  )
}
```

- [ ] **Шаг 2: подключить вкладку**

В `frontend/src/pages/AdminPage.tsx` добавить импорт и заменить заглушку:

```tsx
import AdminUsersTab from './AdminUsersTab'
```

```tsx
            { key: 'users', label: 'Люди', children: <AdminUsersTab /> },
```

- [ ] **Шаг 3: собрать интерфейс**

```powershell
Set-Location C:\TravelmartIntegration\frontend
npm run build
```

Ожидается: `✓ built in …`.

- [ ] **Шаг 4: проверить в браузере**

Поднять сервер на 8123, войти администратором, открыть `http://127.0.0.1:8123/admin?tab=users`:

- список учётных записей виден, у каждой роль выпадающим списком;
- смена роли даёт зелёное сообщение, после перезагрузки страницы роль осталась новой;
- попытка сменить себе роль с «Администратор» на другую (если администратор один)
  даёт красное сообщение с объяснением, роль не меняется;
- у человека без карточки в справочнике 1С стоит оранжевая метка «нет».

Затем остановить процесс на 8123.

- [ ] **Шаг 5: коммит**

```bash
git add frontend/src/pages/AdminUsersTab.tsx frontend/src/pages/AdminPage.tsx
git commit -m "feat(интерфейс): вкладка «Люди» — учётные записи и смена роли"
```

---

### Task 9: Экран — вкладка «Настройки»

**Files:**
- Create: `frontend/src/pages/AdminSettingsTab.tsx`
- Modify: `frontend/src/pages/AdminPage.tsx`

**Interfaces:**
- Consumes: `GET /api/admin/settings`, `PUT /api/admin/settings` (Task 5).

- [ ] **Шаг 1: написать вкладку**

Создать `frontend/src/pages/AdminSettingsTab.tsx`:

```tsx
// Вкладка «Настройки»: то, что администратору можно менять с экрана — без правки
// файла .env и без перезапуска. Остальные выключатели показаны справочно: их
// неверное переключение либо запирает вход всем, либо не подействовало бы до
// перезапуска, а кнопка-обманка хуже её отсутствия.
import { useEffect, useState } from 'react'
import { Alert, App as AntdApp, Button, Input, Space, Switch, Table, Tag, Typography } from 'antd'
import { api, errorText } from '../api'

interface Field {
  key: string
  title: string
  kind: string
  hint: string
  value: string
  from_env: boolean
  env_value: string
  updated_at: string | null
  updated_by: string | null
}

interface ReadonlyFlag {
  key: string
  title: string
  hint: string
  enabled: boolean
}

interface View {
  editable: Field[]
  readonly: ReadonlyFlag[]
}

const TRUE_WORDS = ['1', 'true', 'yes', 'on', 'да', 'вкл']

export default function AdminSettingsTab() {
  const { message } = AntdApp.useApp()
  const [view, setView] = useState<View | null>(null)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setLoading(true)
    api.get<View>('/admin/settings')
      .then(({ data }) => {
        setView(data)
        setDraft(Object.fromEntries(data.editable.map((f) => [f.key, f.value])))
      })
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false))
  }
  useEffect(load, [])

  if (error) return <Alert type="error" showIcon message="Не удалось загрузить настройки" description={error} />

  const changed = (view?.editable ?? []).filter((f) => draft[f.key] !== f.value)

  const save = () => {
    setSaving(true)
    api.put('/admin/settings', { items: changed.map((f) => ({ key: f.key, value: draft[f.key] })) })
      .then(({ data }) => {
        message.success(data.saved ? `Сохранено изменений: ${data.saved}` : 'Изменений не было')
        load()
      })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setSaving(false))
  }

  const reset = (field: Field) => {
    setSaving(true)
    api.put('/admin/settings', { items: [{ key: field.key, value: null }] })
      .then(() => { message.success('Возвращено значение из файла'); load() })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setSaving(false))
  }

  const editor = (f: Field) =>
    f.kind === 'bool' ? (
      <Switch checked={TRUE_WORDS.includes((draft[f.key] ?? '').toLowerCase())}
        onChange={(on) => setDraft({ ...draft, [f.key]: on ? 'true' : 'false' })} />
    ) : (
      <Input style={{ maxWidth: 420 }} value={draft[f.key] ?? ''}
        placeholder={f.kind === 'email_or_empty' ? 'пусто — боевой режим' : undefined}
        onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} />
    )

  const columns = [
    {
      title: 'Настройка', width: 320,
      render: (_: unknown, f: Field) => (
        <Space direction="vertical" size={0}>
          <Typography.Text strong>{f.title}</Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>{f.hint}</Typography.Text>
        </Space>
      ),
    },
    { title: 'Значение', render: (_: unknown, f: Field) => editor(f) },
    {
      title: 'Откуда', width: 220,
      render: (_: unknown, f: Field) => f.from_env
        ? <Typography.Text type="secondary">из файла .env</Typography.Text>
        : (
          <Space direction="vertical" size={0}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              изменено на портале{f.updated_by ? `: ${f.updated_by}` : ''}
            </Typography.Text>
            <Button size="small" type="link" style={{ paddingLeft: 0 }}
              disabled={saving} onClick={() => reset(f)}>
              вернуть значение из файла ({f.env_value || 'пусто'})
            </Button>
          </Space>
        ),
    },
  ]

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Table<Field> rowKey="key" size="small" loading={loading} pagination={false}
        dataSource={view?.editable ?? []} columns={columns} scroll={{ x: 'max-content' }} />
      <Button type="primary" loading={saving} disabled={!changed.length} onClick={save}>
        Сохранить
      </Button>

      <Typography.Title level={5} style={{ marginBottom: 0 }}>
        Меняется только в файле .env
      </Typography.Title>
      <Space direction="vertical" size={4}>
        {(view?.readonly ?? []).map((f) => (
          <Space key={f.key}>
            <Tag color={f.enabled ? 'green' : 'default'}>
              {f.enabled ? 'включено' : 'выключено'}
            </Tag>
            <Typography.Text>{f.title}</Typography.Text>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>{f.hint}</Typography.Text>
          </Space>
        ))}
      </Space>
    </Space>
  )
}
```

- [ ] **Шаг 2: подключить вкладку**

В `frontend/src/pages/AdminPage.tsx`:

```tsx
import AdminSettingsTab from './AdminSettingsTab'
```

```tsx
            { key: 'settings', label: 'Настройки', children: <AdminSettingsTab /> },
```

- [ ] **Шаг 3: собрать интерфейс**

```powershell
Set-Location C:\TravelmartIntegration\frontend
npm run build
```

Ожидается: `✓ built in …`.

- [ ] **Шаг 4: проверить в браузере**

Поднять сервер на 8123, открыть `http://127.0.0.1:8123/admin?tab=settings` администратором:

- пять настроек показаны с подписями и подсказками, у всех «из файла .env»;
- изменение любого поля включает кнопку «Сохранить»; после сохранения у настройки
  появляется «изменено на портале» и ссылка «вернуть значение из файла»;
- ссылка возврата действительно возвращает прежнее значение и метку «из файла .env»;
- адрес портала без `http://` даёт красное сообщение с объяснением и не сохраняется;
- ниже виден блок «Меняется только в файле .env» с шестью метками включено/выключено.

Затем остановить процесс на 8123.

- [ ] **Шаг 5: коммит**

```bash
git add frontend/src/pages/AdminSettingsTab.tsx frontend/src/pages/AdminPage.tsx
git commit -m "feat(интерфейс): вкладка «Настройки» — безопасные значения правятся с экрана"
```

---

### Task 10: Экран — вкладка «Состояние»

**Files:**
- Create: `frontend/src/pages/AdminHealthTab.tsx`
- Modify: `frontend/src/pages/AdminPage.tsx`

**Interfaces:**
- Consumes: `GET /api/admin/health`, `POST /api/admin/check-1c` (Task 6).

- [ ] **Шаг 1: написать вкладку**

Создать `frontend/src/pages/AdminHealthTab.tsx`:

```tsx
// Вкладка «Состояние»: одним взглядом видно, что включено и что происходит.
// Всё считается по своей базе — при открытии экран никуда наружу не ходит.
// Живая проверка 1С вынесена на кнопку: иначе страница висела бы вместе с чужим сервером.
import { useEffect, useState } from 'react'
import { Alert, App as AntdApp, Button, Card, Col, Row, Space, Statistic, Tag, Typography } from 'antd'
import { api, errorText } from '../api'

interface Integration { key: string; title: string; enabled: boolean; target: string }

interface Health {
  email: { enabled: boolean; test_redirect: string; last_day_total: number; last_day_failed: number }
  integrations: Integration[]
  backup: { enabled: boolean; age_hours: number | null; interval_hours: number }
  stages: { stage: string; title: string; count: number }[]
}

const onOff = (on: boolean) =>
  <Tag color={on ? 'green' : 'default'}>{on ? 'включено' : 'выключено'}</Tag>

export default function AdminHealthTab() {
  const { message } = AntdApp.useApp()
  const [data, setData] = useState<Health | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)

  useEffect(() => {
    api.get<Health>('/admin/health')
      .then(({ data }) => setData(data))
      .catch((e) => setError(errorText(e)))
  }, [])

  const check1c = () => {
    setChecking(true)
    api.post<{ ok: boolean; detail: string }>('/admin/check-1c')
      .then(({ data }) => (data.ok ? message.success(data.detail) : message.warning(data.detail)))
      .catch((e) => message.error(errorText(e)))
      .finally(() => setChecking(false))
  }

  if (error) return <Alert type="error" showIcon message="Не удалось получить состояние" description={error} />
  if (!data) return <Card loading />

  const backupText = data.backup.age_hours === null
    ? 'копий ещё нет'
    : `${data.backup.age_hours} ч назад`

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Row gutter={[16, 16]}>
        <Col xs={24} md={12} xl={8}>
          <Card size="small" title="Рассылка писем">
            <Space direction="vertical" size={4} style={{ width: '100%' }}>
              {onOff(data.email.enabled)}
              <Statistic title="Писем за сутки" value={data.email.last_day_total} />
              <Typography.Text type={data.email.last_day_failed ? 'danger' : 'secondary'}>
                Не доставлено за сутки: {data.email.last_day_failed}
              </Typography.Text>
              {data.email.test_redirect && (
                <Alert type="warning" showIcon
                  message={`Тестовый режим: всё уходит на ${data.email.test_redirect}`} />
              )}
            </Space>
          </Card>
        </Col>

        <Col xs={24} md={12} xl={8}>
          <Card size="small" title="Резервные копии">
            <Space direction="vertical" size={4}>
              {onOff(data.backup.enabled)}
              <Typography.Text>Последняя копия: {backupText}</Typography.Text>
              <Typography.Text type="secondary">
                Копия делается раз в {data.backup.interval_hours} ч.
              </Typography.Text>
            </Space>
          </Card>
        </Col>

        <Col xs={24} md={12} xl={8}>
          <Card size="small" title="Внешние системы">
            <Space direction="vertical" size={6} style={{ width: '100%' }}>
              {data.integrations.map((i) => (
                <Space key={i.key} wrap>
                  {onOff(i.enabled)}
                  <Typography.Text>{i.title}</Typography.Text>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>{i.target}</Typography.Text>
                </Space>
              ))}
              <Button size="small" loading={checking} onClick={check1c}>
                Проверить связь с 1С
              </Button>
            </Space>
          </Card>
        </Col>
      </Row>

      <Card size="small" title="Заявки по этапам">
        <Row gutter={[16, 16]}>
          {data.stages.map((s) => (
            <Col key={s.stage} xs={12} md={6}>
              <Statistic title={s.title} value={s.count} />
            </Col>
          ))}
        </Row>
      </Card>
    </Space>
  )
}
```

- [ ] **Шаг 2: подключить вкладку**

В `frontend/src/pages/AdminPage.tsx`:

```tsx
import AdminHealthTab from './AdminHealthTab'
```

```tsx
            { key: 'health', label: 'Состояние', children: <AdminHealthTab /> },
```

- [ ] **Шаг 3: собрать интерфейс**

```powershell
Set-Location C:\TravelmartIntegration\frontend
npm run build
```

Ожидается: `✓ built in …`.

- [ ] **Шаг 4: проверить в браузере**

Поднять сервер на 8123, открыть `http://127.0.0.1:8123/admin` администратором:

- три карточки сверху (рассылка, копии, внешние системы) и полоса «Заявки по этапам»;
- кнопка «Проверить связь с 1С» при `ONEC_ENABLED=false` даёт жёлтое сообщение
  «1С не подключена…», страница остаётся живой;
- если в настройках задан тестовый получатель писем — в карточке рассылки видно
  жёлтое предупреждение об этом.

Затем остановить процесс на 8123.

- [ ] **Шаг 5: коммит**

```bash
git add frontend/src/pages/AdminHealthTab.tsx frontend/src/pages/AdminPage.tsx
git commit -m "feat(интерфейс): вкладка «Состояние» — что включено, письма, копии, этапы"
```

---

### Task 11: Документация и итоговая проверка

**Files:**
- Modify: `CLAUDE.md` (точечная правка, не пересоздавать)
- Modify: `docs/КОНТЕКСТ — передача агенту.md`
- Modify: `docs/Карта функционала (рабочий список).md`
- Modify: `backend/.env.example`

- [ ] **Шаг 1: прогнать все тесты**

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
foreach ($t in 'test_ad_login','test_admin_panel','test_backup','test_booking_fact','test_corteos','test_finalize','test_handoff','test_limits_edit','test_module3','test_module5','test_module15','test_ticketing','test_v40','test_validation','test_visibility') {
  Write-Host "== $t"; & '.\.venv\Scripts\python.exe' "$t.py" | Select-Object -Last 2
}
```

Ожидается: у всех пятнадцати `FAIL: 0`. Любой красный — чинить до конца задачи.

- [ ] **Шаг 2: пометить настройки в `.env.example`**

Рядом с `EMAIL_ENABLED`, `NOTIFY_TEST_REDIRECT`, `APP_BASE_URL`, `TITUL_EMAIL` и
`LIMITS_EDITORS` дописать одну общую строку-пояснение перед этой группой:

```
# Эти пять настроек можно менять на экране «Администрирование → Настройки» —
# значение из базы перекрывает то, что записано здесь. Значение из файла
# действует, пока настройку не трогали на портале (или пока её там не сбросили).
```

- [ ] **Шаг 3: обновить CLAUDE.md**

Добавить в конец списка сделанного:

```markdown
### ✅ Раздел «Администрирование» (2026-08-03)
Пункт меню «Журнал» заменён на «Администрирование» (`/admin`) — рамка с пятью вкладками:
Состояние · Люди · Настройки · Действия · Письма. Всё только для роли администратора,
проверка на сервере.
- **Настройки живут в базе поверх `.env`**: есть строка в таблице `settings` — берём её,
  нет — берём из файла; «сбросить» = удалить строку. Правило в одном месте —
  `services/appsettings.py`, там же белый список из пяти безопасных настроек
  (`EMAIL_ENABLED`, `NOTIFY_TEST_REDIRECT`, `APP_BASE_URL`, `TITUL_EMAIL`, `LIMITS_EDITORS`).
  ⚠️ Эти пять читать ТОЛЬКО через `appsettings`: чтение `settings.X` в обход слоя означает
  переключатель, который щёлкает, а поведение не меняет. Переведены `notify.py` (три места),
  `booking_finalize.py`, `can_edit_limits` (получила первым аргументом сессию базы).
- Выключатели домена, 1С, Демлинка, чтения почты и копий панель ПОКАЗЫВАЕТ, но менять
  не даёт: первые запирают вход всем, вторые подхватываются только при старте портала.
  Кнопки «перезапустить портал» нет — процесс живёт под другой учётной записью Windows.
- Люди: список учёток с ролью, последним входом (новый столбец `users.last_login_at`,
  пишется во всех трёх дверях входа) и признаком «есть ли карточка в справочнике 1С».
  Одно действие — сменить роль. Последний администратор не может разжаловать сам себя.
  ⚠️ При включённом входе через домен роль пересчитывается из групп AD при каждом входе —
  правка в панели переживает вход только для роли «Администратор».
- Состояние: рассылка (вкл + письма за сутки + недоставленные), возраст резервной копии,
  выключатели внешних систем, заявки по этапам. Считается по своей базе; живая проверка
  1С — отдельной кнопкой (`POST /api/admin/check-1c` → операция `diag` расширения).
- Каждое изменение роли и настройки — в общий журнал, с прежним и новым значением.
Тест: `backend/test_admin_panel.py`.
```

- [ ] **Шаг 4: обновить контекст передачи**

В `docs/КОНТЕКСТ — передача агенту.md`:
- в разделе «Как запускать» поправить число тестов на **пятнадцать** и дописать
  `test_admin_panel` в список;
- дописать, что пять настроек теперь меняются на экране, и правка `.env` для них —
  запасной путь, действующий только пока настройку не трогали на портале.

- [ ] **Шаг 5: обновить карту функционала**

В `docs/Карта функционала (рабочий список).md` в пункте «11. Журналы» дописать, что журнал
переехал во вкладки раздела «Администрирование», и добавить новый пункт:

```markdown
### 16. Администрирование — ✅ ГОТОВО (2026-08-03)
Раздел `/admin` для роли администратора: состояние системы, учётные записи и смена роли,
безопасные настройки поверх `.env` (без перезапуска), журналы действий и писем.
Не входит намеренно: заведение учёток и пароли (уезжают в домен), выключатели домена
и фоновых опросов (показаны, но не редактируются), кнопка перезапуска портала.
Тест `test_admin_panel.py`.
```

- [ ] **Шаг 6: коммит**

```bash
git add CLAUDE.md "docs/КОНТЕКСТ — передача агенту.md" "docs/Карта функционала (рабочий список).md" backend/.env.example
git commit -m "docs: раздел «Администрирование» — записано в правила, контекст и карту"
```

- [ ] **Шаг 7: сказать владельцу, что от него нужно**

Одним сообщением, простыми словами:
1. перезапустить портал — иначе не появится столбец «последний вход» и новый раздел;
2. после перезапуска — Ctrl+F5 в браузере;
3. пункт меню «Журнал» теперь называется «Администрирование», журнал внутри него —
   на вкладках «Действия» и «Письма»;
4. пять настроек теперь меняются с экрана, и **значение с экрана сильнее файла `.env`**:
   если после правки файла ничего не изменилось — значит настройку правили на портале,
   нажмите там «вернуть значение из файла»;
5. отправить ветку на GitHub (`git push origin feature/admin-panel`) — у агента
   отправка заблокирована.
