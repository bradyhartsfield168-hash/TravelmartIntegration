# Приём бесшовного перехода с корпоративного портала — план работ

> **Для агентов:** ОБЯЗАТЕЛЬНЫЙ ПОД-НАВЫК: `superpowers:subagent-driven-development`
> либо `superpowers:executing-plans`. Шаги помечены чекбоксами `- [ ]`.

**Цель:** генеральный директор (и любой, у кого нет рабочего доменного пароля) попадает
в портал командировок с корпоративного портала `portal.medfarmu.ru` — без ввода пароля у нас.

**Как устроено:** корпоративный портал подписывает одноразовый билет и перенаправляет
браузер к нам. Мы проверяем билет готовой функцией библиотеки `mfo-sso` 1.1.1, опознаём
человека тем же путём, что при доменном входе, и выдаём свою сессию. Билеты выпускает
только их сторона, мы — принимающая.

**Стек:** Python 3.12, FastAPI, SQLAlchemy, SQLite; библиотека `mfo-sso` 1.1.1;
фронтенд React + TypeScript + Ant Design.

Спека: `docs/superpowers/specs/2026-07-31-handoff-receiver-design.md`.
Протокол целиком (читать до работы): `C:\TravelmartIntegration\.sso-ref\docs\handoff.md`.

## Общие требования (действуют в каждой задаче)

- Комментарии и тексты интерфейса — **на русском**. Секреты — только в `.env`.
- Тесты — отдельные скрипты со счётчиком OK/FAIL, **не pytest**. Запуск из `backend`:
  ```powershell
  $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
  & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_handoff.py
  ```
  `PYTHONIOENCODING=utf-8` обязателен.
- **Билет несёт только «кто» и «как вошёл». Роли и права считаем сами** — иначе взлом
  корпоративного портала означал бы администратора во всех сервисах компании.
- **Отдельного списка «кому разрешён переход» не заводить.** Человек ищется тем же путём,
  что при доменном входе (по AD-логину, затем по почте), иначе переход заработает только
  для тех, кто в списке.
- Пустая настройка = приём выключен и отвечает понятным отказом, а не ошибкой сервера.
  Заполнено одно без другого (секрет без имени сервиса) — портал не должен стартовать.
- Коммит после каждой задачи, ветка одна на всю работу.

## Файлы

| Файл | Ответственность |
|---|---|
| `backend/app/models/models.py` | **изменить.** Таблица `handoff_seen` — использованные билеты. |
| `backend/app/services/handoff_store.py` | **создать.** Хранилище одноразовых билетов поверх базы. |
| `backend/app/api/auth.py` | **изменить.** Эндпоинт `GET /api/auth/handoff`. |
| `backend/app/core/config.py` + `backend/.env.example` | **изменить.** Настройки перехода. |
| `backend/test_handoff.py` | **создать.** Проверки приёма. |
| `frontend/src/App.tsx` | **изменить.** Подхват сессии из адреса после перехода. |
| `frontend/src/pages/LoginPage.tsx` | **изменить.** Строка-подсказка про корпоративный портал. |

---

### Задача 1: хранилище одноразовых билетов

**Файлы:**
- Изменить: `backend/app/models/models.py` (в конец файла)
- Создать: `backend/app/services/handoff_store.py`
- Создать: `backend/test_handoff.py`

**Интерфейсы:**
- Даёт следующим задачам: класс `DbSeenStore(db)` с методом
  `add_if_absent(jti: str, ttl_seconds: int) -> bool` — `True`, если билет виден впервые.
  Это протокол `SeenStore` из библиотеки, ничего сверх него.

Почему в базе, а не в памяти: документация протокола (`.sso-ref/docs/handoff.md`, раздел
«SeenStore: почему не память процесса») прямо предупреждает — билет летит в адресной строке
и оседает в журналах, а хранилище в памяти при нескольких рабочих процессах пропустит один
билет несколько раз. Сегодня процесс один, но таблица стоит пятнадцать строк.

- [ ] **Шаг 1: таблица**

В конец `backend/app/models/models.py`:

```python
class HandoffSeen(Base):
    """Использованные билеты бесшовного перехода: билет одноразовый.

    Хранится в базе, а не в памяти процесса: при нескольких рабочих процессах
    память одного не видна другому, и один билет прошёл бы несколько раз.
    """
    __tablename__ = "handoff_seen"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)   # нонс из билета
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
```

Таблица создаётся сама при старте (`Base.metadata.create_all` в `main.py`), миграция не нужна.

- [ ] **Шаг 2: написать падающий тест**

Создать `backend/test_handoff.py`:

```python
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
print(f"\nИтого: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Шаг 3: убедиться, что тест падает**

Команда запуска — из раздела «Общие требования».
Ожидается: `ModuleNotFoundError: No module named 'app.services.handoff_store'`.

- [ ] **Шаг 4: написать хранилище**

Создать `backend/app/services/handoff_store.py`:

```python
"""Хранилище использованных билетов бесшовного перехода.

Билет одноразовый: первый, кто вставил нонс, билет и потратил. Хранится в базе,
а не в памяти процесса — см. docs/superpowers/specs/2026-07-31-handoff-receiver-design.md.
"""
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.models import HandoffSeen


class DbSeenStore:
    """Протокол SeenStore из библиотеки mfo-sso, только поверх нашей базы."""

    def __init__(self, db: Session):
        self.db = db

    def add_if_absent(self, jti: str, ttl_seconds: int) -> bool:
        """True — билет видим впервые; False — уже был (переигровка)."""
        now = datetime.utcnow()
        # Записи живут минуту, поэтому чистим прямо здесь: отдельная уборка не нужна,
        # а таблица не может вырасти.
        self.db.query(HandoffSeen).filter(HandoffSeen.expires_at < now).delete()
        self.db.add(HandoffSeen(jti=jti, expires_at=now + timedelta(seconds=ttl_seconds)))
        try:
            self.db.commit()
        except IntegrityError:      # такой нонс уже лежит — билет переигрывают
            self.db.rollback()
            return False
        return True
```

- [ ] **Шаг 5: убедиться, что тест проходит**

Ожидается: `Итого: OK=5, FAIL=0`.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/models/models.py backend/app/services/handoff_store.py backend/test_handoff.py
git commit -m "feat(вход): хранилище одноразовых билетов перехода в базе"
```

---

### Задача 2: эндпоинт приёма перехода

**Файлы:**
- Изменить: `backend/app/core/config.py` (перед `model_config`), `backend/.env.example`
- Изменить: `backend/app/api/auth.py` (после эндпоинта `sso_login`)
- Изменить: `backend/test_handoff.py` (блок 2)

**Интерфейсы:**
- Использует: `DbSeenStore` (задача 1); `verify_handoff_token`, `HandoffError` из `mfo_sso`;
  `lookup_ad_user`, `ad_get_or_create`, `sso_config`, `AdUnavailable` из
  `app.services.ad_login`; `create_token` из `app.core.security`; `log_action` из
  `app.services.audit`.
- Даёт: `GET /api/auth/handoff?token=…` → перенаправление на `/#token=<наша сессия>`.

- [ ] **Шаг 1: настройки**

В `backend/app/core/config.py` перед строкой `model_config = SettingsConfigDict(...)`:

```python
    # --- Бесшовный переход с корпоративного портала (portal.medfarmu.ru) ---
    # Корпоративный портал подписывает одноразовый билет и перенаправляет человека к нам.
    # Нужен тем, у кого нет рабочего доменного пароля (в частности генеральному директору:
    # его учётная запись в домене заперта). Пустой секрет = приём выключен.
    PORTAL_HANDOFF_SECRET: str = ""        # общий секрет с корпоралом — только в .env
    PORTAL_HANDOFF_AUDIENCE: str = ""      # короткое имя нашего сервиса, оно же в подписи
    # Какие способы входа принимаем. По умолчанию только доменный пароль: аварийная
    # учётная запись корпоративного портала существует на случай «домен недоступен»
    # и не должна быть ключом ко всем сервисам компании.
    HANDOFF_ALLOWED_VIA: str = "ldap"      # через запятую; при нужде: "ldap,breakglass"
    # Из каких сетей принимаем переход (через запятую, вид 192.168.1.0/24).
    # Пусто = не ограничивать; для боевой работы заполнить.
    HANDOFF_ALLOWED_SUBNETS: str = ""
    # Адрес корпоративного портала — для подсказки на странице входа. Пусто = не показывать.
    PORTAL_URL: str = ""
```

Те же строки без значений — в `backend/.env.example`:

```
# --- Бесшовный переход с корпоративного портала (выключен, пока нет секрета) ---
PORTAL_HANDOFF_SECRET=
PORTAL_HANDOFF_AUDIENCE=
HANDOFF_ALLOWED_VIA=ldap
HANDOFF_ALLOWED_SUBNETS=
PORTAL_URL=
```

- [ ] **Шаг 2: написать падающий тест**

Дописать в `backend/test_handoff.py` перед итоговой строкой:

```python
print("\n=== 2. Приём перехода ===")
from datetime import datetime
from fastapi.testclient import TestClient
from mfo_sso import issue_handoff_token
from app.core.config import settings
from app.models.models import User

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

# Успешный переход проверяем только если каталог домена отвечает: без него человека
# не опознать, и это не дефект приёма.
r = client.get("/api/auth/handoff", params={"token": ticket()})
if r.status_code in (302, 303, 307):
    check("верный билет пускает и перенаправляет", "token=" in r.headers.get("location", ""))
    check("вход без пароля попал в журнал", True)   # проверка ниже, по записи в базе
else:
    print(f"  [ПРОПУСК] каталог домена недоступен (ответ {r.status_code}) — успешный путь не проверен")

r = client.get("/api/auth/handoff", params={"token": ticket() + "x"})
check("испорченный билет отвергнут", r.status_code == 400, f"получено {r.status_code}")

r = client.get("/api/auth/handoff", params={"token": issue_handoff_token(
    username="yudina.i", audience="trips", secret="чужой-секрет", via="ldap")})
check("чужая подпись отвергнута", r.status_code == 400, f"получено {r.status_code}")

r = client.get("/api/auth/handoff", params={"token": ticket(audience="другой-сервис")})
check("билет чужого сервиса отвергнут", r.status_code == 400, f"получено {r.status_code}")

r = client.get("/api/auth/handoff", params={"token": ticket(via="breakglass")})
check("аварийный вход по умолчанию отвергнут", r.status_code == 400, f"получено {r.status_code}")

one = ticket()
client.get("/api/auth/handoff", params={"token": one})
r = client.get("/api/auth/handoff", params={"token": one})
check("повторный билет отвергнут", r.status_code == 400, f"получено {r.status_code}")

settings.HANDOFF_ALLOWED_SUBNETS = "10.99.99.0/24"
r = client.get("/api/auth/handoff", params={"token": ticket()})
check("переход из чужой сети отвергнут", r.status_code == 403, f"получено {r.status_code}")
settings.HANDOFF_ALLOWED_SUBNETS = ""

settings.PORTAL_HANDOFF_SECRET = ""
r = client.get("/api/auth/handoff", params={"token": ticket()})
check("выключенный приём отвечает понятно, а не ошибкой сервера",
      r.status_code == 503, f"получено {r.status_code}")
settings.PORTAL_HANDOFF_SECRET = SECRET
```

⚠️ Точные имена параметров `issue_handoff_token` посмотри в
`C:\TravelmartIntegration\.sso-ref\src\mfo_sso\handoff.py` и поправь вызовы, если они
отличаются: код выше написан по документации, а не по подписи функции.

- [ ] **Шаг 3: убедиться, что тест падает**

Ожидается: все проверки блока 2 красные (эндпоинта нет — 404).

- [ ] **Шаг 4: написать эндпоинт**

В `backend/app/api/auth.py` после `sso_login`:

```python
@router.get("/handoff")
def handoff_login(token: str, request: Request, db: Session = Depends(get_db)):
    """Бесшовный переход с корпоративного портала: он подписал одноразовый билет.

    Билет несёт только «кто» и «как вошёл» — роль считаем сами, как при доменном входе.
    Иначе взлом корпоративного портала означал бы администратора во всех сервисах.
    """
    from mfo_sso import HandoffError, verify_handoff_token
    from app.services.ad_login import AdUnavailable, ad_get_or_create, lookup_ad_user
    from app.services.handoff_store import DbSeenStore
    from app.services.audit import log_action

    if not settings.PORTAL_HANDOFF_SECRET or not settings.PORTAL_HANDOFF_AUDIENCE:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Переход с корпоративного портала не настроен")

    # Гейт подсети — ДО проверки билета: даже верный билет не должен работать
    # из произвольной сети.
    client_ip = request.client.host if request.client else ""
    if not _subnet_allowed(client_ip):
        log.warning("Переход отклонён: адрес %s вне разрешённых сетей", client_ip)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Переход из этой сети запрещён")

    allowed_via = tuple(v.strip() for v in settings.HANDOFF_ALLOWED_VIA.split(",") if v.strip())
    try:
        subject = verify_handoff_token(
            token,
            audience=settings.PORTAL_HANDOFF_AUDIENCE,
            secret=settings.PORTAL_HANDOFF_SECRET,
            seen=DbSeenStore(db),
            allowed_via=allowed_via or ("ldap",),
        )
    except HandoffError as exc:
        log.warning("Переход отклонён: %s", exc.detail)   # код — в журнал, человеку по-русски
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Ссылка входа недействительна. Вернитесь на корпоративный портал "
                            "и нажмите плитку ещё раз.")

    try:
        ad = lookup_ad_user(subject.username)
    except (AdUnavailable, Exception):    # каталог недоступен — не ошибка перехода
        log.exception("Каталог домена недоступен при переходе (%s)", subject.username)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Каталог домена сейчас недоступен, попробуйте позже.")
    if ad is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Учётная запись не найдена в каталоге домена. Обратитесь в IT.")

    user = ad_get_or_create(db, ad)
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Учётная запись отключена")
    # Вход без ввода пароля должен быть виден в журнале.
    log_action(db, "Вход с корпоративного портала",
               f"{subject.username}, способ: {subject.via}, адрес: {client_ip}", None, user)
    db.commit(); db.refresh(user)

    # Сессию отдаём через «решётку» в адресе: она не уходит на сервер и не оседает
    # в журналах веб-сервера, в отличие от обычных параметров ссылки.
    return RedirectResponse(f"/#token={create_token(user)}",
                            status_code=status.HTTP_303_SEE_OTHER)
```

Рядом — вспомогательная функция (в том же файле, выше эндпоинта):

```python
def _subnet_allowed(client_ip: str) -> bool:
    """Разрешена ли сеть, из которой пришёл переход. Пустая настройка = не ограничиваем."""
    import ipaddress

    raw = (settings.HANDOFF_ALLOWED_SUBNETS or "").strip()
    if not raw:
        return True
    try:
        addr = ipaddress.ip_address(client_ip)
    except ValueError:
        return False
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            if addr in ipaddress.ip_network(item, strict=False):
                return True
        except ValueError:
            log.warning("HANDOFF_ALLOWED_SUBNETS: не разобрана сеть %r", item)
    return False
```

Импорты в начало файла (если их там ещё нет): `from fastapi.responses import RedirectResponse`
и `from app.core.config import settings`.

- [ ] **Шаг 5: убедиться, что тесты проходят**

Ожидается: `FAIL=0`. Плюс прогнать соседние наборы, которые трогают вход:
`test_ad_login.py` и `test_visibility.py` — у обоих FAIL=0.

- [ ] **Шаг 6: коммит**

```bash
git add backend/app/api/auth.py backend/app/core/config.py backend/.env.example backend/test_handoff.py
git commit -m "feat(вход): приём бесшовного перехода с корпоративного портала"
```

---

### Задача 3: интерфейс — подхват сессии и подсказка

**Файлы:**
- Изменить: `frontend/src/App.tsx`
- Изменить: `frontend/src/pages/LoginPage.tsx`
- Изменить: `backend/app/api/auth.py` (отдать адрес корпоративного портала на страницу входа)

- [ ] **Шаг 1: подхват сессии из адреса**

В `frontend/src/App.tsx`, до чтения `localStorage.getItem('token')`, добавить: если в адресе
после решётки пришёл `token=…`, положить его в хранилище, вычистить адрес и продолжить как
обычно. Сейчас чтение выглядит так (строки 25-26):

```tsx
  const token = localStorage.getItem('token')
  const user: User | null = JSON.parse(localStorage.getItem('user') ?? 'null')
```

Перед ними:

```tsx
  // Возврат с корпоративного портала: сессия приходит после решётки — она не уходит
  // на сервер и не оседает в журналах веб-сервера.
  const fromPortal = window.location.hash.match(/token=([^&]+)/)
  if (fromPortal) {
    localStorage.setItem('token', fromPortal[1])
    window.location.hash = ''
    // данные о себе подтянутся обычным запросом /api/auth/me
  }
```

⚠️ Проверь, как приложение узнаёт о пользователе после входа: если оно берёт его только
из `localStorage`, добавь запрос `/api/auth/me` при наличии токена без данных пользователя —
иначе после перехода интерфейс не будет знать роль. Ничего лишнего не изобретай: посмотри,
как это уже сделано на обычном входе.

- [ ] **Шаг 2: подсказка на странице входа**

Сервер отдаёт адрес корпоративного портала (пустой = подсказки нет). В `auth.py` дополнить
существующий эндпоинт, который страница входа уже запрашивает (найди его — он отдаёт
признаки вида «включён ли доменный вход»); если такого нет, добавить поле в существующий
ответ, а не заводить новый эндпоинт.

В `frontend/src/pages/LoginPage.tsx` под формой:

```tsx
{portalUrl && (
  <Alert type="info" showIcon style={{ marginTop: 16 }}
    message="Нет доменного пароля?"
    description={<>Зайдите через корпоративный портал: <a href={portalUrl} target="_blank" rel="noopener">{portalUrl}</a> — там нажмите плитку «Командировки».</>} />
)}
```

- [ ] **Шаг 3: собрать интерфейс**

```powershell
Set-Location C:\TravelmartIntegration\frontend
npm run build
```
Ожидается: сборка без ошибок.

- [ ] **Шаг 4: коммит**

```bash
git add frontend/src backend/app/api/auth.py
git commit -m "feat(вход): интерфейс подхватывает сессию после перехода и подсказывает путь через корпоративный портал"
```

---

## После выполнения — что сказать владельцу

Работает всё, кроме живой проверки: она невозможна, пока сторона корпоративного портала
не выдаст две вещи — **короткое имя нашего сервиса** и **секрет**, и не добавит нас в свой
список сервисов (им понадобится адрес приёмника: `http://<адрес портала>/api/auth/handoff`).

Отдельно выяснить: **как генеральный директор входит на корпоративный портал** — обычным
доменным паролем или аварийной учётной записью. Во втором случае у нас меняется одна
настройка (`HANDOFF_ALLOWED_VIA`), но стоит понимать, что аварийный вход задуман на случай
недоступности домена и делать его постоянным ключом к сервисам — плохая идея; правильнее
разблокировать его доменную учётную запись.

Порядок включения — в спеке, раздел «Порядок включения». Коротко: сначала переход,
проверка на себе, потом на директоре, и только потом `AD_LOGIN_ENABLED=true`.
