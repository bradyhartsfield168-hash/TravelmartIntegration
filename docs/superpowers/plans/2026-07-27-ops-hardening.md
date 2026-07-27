# Эксплуатационная надёжность: план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Шаги — чекбоксы.

**Goal:** Портал поднимается после перезагрузки, сам делает резервные копии, пишет технические сбои в журнал и имеет человеческий README.

**Architecture:** Три маленьких независимых куска: правка `start_server.bat`; модуль журнала `app/core/logs.py` + запись в 13 местах, где ошибка гасилась молча; модуль копий `app/services/backup.py` (фоновый поток по образцу почтового опроса + ручной запуск). Плюс README.

**Tech Stack:** Python 3.12 (только stdlib: `logging`, `sqlite3`, `shutil`, `threading`), FastAPI, SQLAlchemy. Новых зависимостей НЕ добавляем.

**Spec:** `docs/superpowers/specs/2026-07-27-ops-hardening-design.md`

## Global Constraints

- Python — ТОЛЬКО из окружения проекта: `C:\TravelmartIntegration\backend\.venv\Scripts\python.exe`. Системный не использовать.
- Запуск тестов (PowerShell): `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' <файл>`.
- Тесты — отдельные скрипты в стиле `test_finalize.py` (счётчик OK/FAIL, `sys.exit(1 if fail else 0)`). **Не pytest.**
- Комментарии и тексты — на русском. Ponytail: минимальный работающий код, без абстракций «на будущее».
- Ветка `feature/ops-hardening`, коммит после каждой задачи.
- Никаких новых зависимостей в `requirements.txt`.
- **В журнал не писать пароли, токены и содержимое `.env`.**
- Поведение при сбоях не менять: где ошибка гасилась — она гасится и дальше, добавляется только запись в журнал.

## File Structure

| Файл | Ответственность |
|---|---|
| `start_server.bat` (изменить) | Запуск сервера правильным интерпретатором |
| `backend/app/core/logs.py` (создать) | Настройка технического журнала, путь к файлу журнала |
| `backend/app/services/backup.py` (создать) | Копия базы и документов, чистка старых, фоновый поток, ручной запуск |
| `backend/app/core/config.py` (изменить) | Пять настроек `BACKUP_*` |
| `backend/app/main.py` (изменить) | Вызов `setup_logging()`, запуск потока копий, запись в 2 местах гашения |
| `backend/app/services/notify.py`, `services/pdf_service.py`, `integrations/active_directory.py`, `integrations/mail_reader.py`, `integrations/onec_zup.py` (изменить) | Запись в журнал в остальных 11 местах гашения |
| `backend/test_backup.py` (создать) | Проверка копий, чистки и журнала |
| `.gitignore` (изменить) | Игнор `backups/` и `logs/` |
| `README.md` (переписать) | Инструкция для владельца + для программиста |

---

## Task 1: Починить запуск сервера

**Files:**
- Modify: `start_server.bat`

**Interfaces:**
- Consumes: ничего.
- Produces: рабочий запуск портала. Остальные задачи от него не зависят.

- [ ] **Step 1: Убедиться, что старый путь действительно мёртв**

Run (PowerShell): `Test-Path 'C:\Users\team666\python312\tools\python.exe'; Test-Path 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe'`
Expected: `False`, затем `True`. Это и есть причина, по которой портал не поднимается.

- [ ] **Step 2: Заменить содержимое `start_server.bat` целиком**

```bat
@echo off
REM ========================================================================
REM  Запуск сервера портала согласования командировок.
REM  Сервер отдаёт и интерфейс, и API на одном порту 8000 — открывать
REM  http://localhost:8000  (или http://192.168.1.222:8000 из сети компании).
REM  Перед первым запуском собери интерфейс: cd frontend ^&^& npm run build
REM  Останов — закрыть это окно или нажать Ctrl+C.
REM ========================================================================
set "PY=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo.
    echo [ОШИБКА] Не найден Python проекта:
    echo    %PY%
    echo.
    echo Окружение не создано или папка backend\.venv удалена.
    echo Обратитесь к разработчику — без него сервер не запустится.
    echo.
    pause
    exit /b 1
)
cd /d "%~dp0backend"
"%PY%" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
echo.
echo Сервер остановлен.
pause
```

- [ ] **Step 3: Проверить запуск**

Запустить `start_server.bat` двойным щелчком.
Expected: в окне появляется `Uvicorn running on http://0.0.0.0:8000`; браузер по `http://localhost:8000` открывает портал. Закрыть окно.

- [ ] **Step 4: Проверить понятность ошибки**

Временно переименовать `backend\.venv` в `backend\.venv_off`, запустить `start_server.bat`.
Expected: окно НЕ закрывается, видно сообщение `[ОШИБКА] Не найден Python проекта`. Вернуть имя папки обратно (`.venv`).

- [ ] **Step 5: Коммит**

```bash
git add start_server.bat
git commit -m "fix(запуск): start_server.bat зовёт Python проекта вместо удалённого каталога прежнего исполнителя"
```

---

## Task 2: Технический журнал

**Files:**
- Create: `backend/app/core/logs.py`
- Modify: `backend/app/main.py`, `backend/app/services/notify.py`, `backend/app/services/pdf_service.py`, `backend/app/integrations/active_directory.py`, `backend/app/integrations/mail_reader.py`, `backend/app/integrations/onec_zup.py`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: ничего.
- Produces: `app.core.logs.setup_logging() -> Path` (настраивает запись, возвращает путь к файлу) и константа `app.core.logs.LOG_FILE: Path`. Их использует Task 3 (модуль копий пишет туда ошибки) и тест из Task 3.

- [ ] **Step 1: Создать `backend/app/core/logs.py`**

```python
"""Технический журнал сервера: сюда попадают сбои интеграций (почта, 1С, AD, разбор PDF).

Это НЕ журнал действий по заявке (тот живёт в базе, таблица audit_log, и виден людям).
Здесь — технические ошибки для разбора: что именно сломалось и когда.
Файл сам обрезается по размеру, бесконечно расти не будет.

ВАЖНО: пароли, токены и содержимое .env сюда писать нельзя.
"""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parents[2] / "logs"   # backend/logs
LOG_FILE = LOG_DIR / "portal.log"


def setup_logging() -> Path:
    """Включает запись журнала в backend/logs/portal.log. Вызывается один раз при старте."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if any(getattr(h, "_portal", False) for h in root.handlers):
        return LOG_FILE                       # уже настроено — второй раз не добавляем
    handler = RotatingFileHandler(LOG_FILE, maxBytes=2 * 1024 * 1024,
                                  backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler._portal = True                    # метка «наш обработчик»
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return LOG_FILE
```

- [ ] **Step 2: Включить журнал при старте — `backend/app/main.py`**

Найти начало файла:

```python
from app.models.db import Base, engine
from app.api import auth, requests as requests_api, files as files_api
```

Заменить на (журнал включаем ДО создания таблиц, чтобы сбои миграций тоже попадали в файл):

```python
import logging

from app.core.logs import setup_logging
from app.models.db import Base, engine
from app.api import auth, requests as requests_api, files as files_api

setup_logging()
log = logging.getLogger("portal.main")
```

- [ ] **Step 3: Место гашения 1 из 13 — мини-миграции (`main.py`, функция `_safe_exec`)**

Было:

```python
def _safe_exec(conn, sql: str):
    try:
        conn.execute(_sql_text(sql))
        conn.commit()
    except Exception:
        pass
```

Стало:

```python
def _safe_exec(conn, sql: str):
    try:
        conn.execute(_sql_text(sql))
        conn.commit()
    except Exception as exc:
        # «колонка уже есть» — обычное дело при каждом старте, это не сбой.
        # Всё остальное — настоящая проблема со структурой базы, её надо видеть.
        known = "duplicate column" in str(exc).lower()
        log.log(logging.DEBUG if known else logging.WARNING,
                "Мини-миграция не выполнена (%s): %s", sql[:60], exc)
```

- [ ] **Step 4: Место 2 из 13 — почтовый опрос (`main.py`, внутри `_start_mail_poller`)**

Было:

```python
            except Exception:
                pass  # сбой чтения почты не должен ронять сервер
```

Стало:

```python
            except Exception:
                log.exception("Сбой авточтения почты")  # сервер не роняем, но след остаётся
```

- [ ] **Step 5: Место 3 из 13 — отправка письма (`backend/app/services/notify.py`, строка ~291)**

Добавить в начало файла (после существующих импортов):

```python
import logging

log = logging.getLogger("portal.notify")
```

Было:

```python
        except Exception as exc:  # сеть, таймаут и т.п. — фиксируем, но не роняем процесс
            status = f"ошибка отправки: {exc.__class__.__name__}"
```

Стало:

```python
        except Exception as exc:  # сеть, таймаут и т.п. — фиксируем, но не роняем процесс
            status = f"ошибка отправки: {exc.__class__.__name__}"
            log.warning("Письмо «%s» на %s не отправлено: %s", subject, to_email, exc)
```

- [ ] **Step 6: Место 4 из 13 — открытие PDF (`backend/app/services/pdf_service.py`, строка ~86)**

Добавить в начало файла (после существующих импортов):

```python
import logging

log = logging.getLogger("portal.pdf")
```

Было:

```python
    except Exception:
        raise TicketParseError("Не удалось открыть PDF — файл повреждён или это не PDF.")
```

Стало (настоящая причина сейчас теряется целиком — записываем её):

```python
    except Exception as exc:
        log.warning("PDF не открылся (%s): %s", path, exc)
        raise TicketParseError("Не удалось открыть PDF — файл повреждён или это не PDF.")
```

- [ ] **Step 7: Места 5–8 из 13 — Active Directory (`backend/app/integrations/active_directory.py`)**

Добавить в начало файла (после существующих импортов):

```python
import logging

log = logging.getLogger("portal.ad")
```

Строка ~52 (перебор вариантов логина). Было:

```python
            except Exception:
                continue
```

Стало (пароль НЕ логируем — только вариант логина):

```python
            except Exception as exc:
                log.debug("AD: подключение вариантом логина не удалось: %s", exc)
                continue
```

Строка ~63 (чтение отображаемого имени). Было:

```python
            except Exception:
                pass
```

Стало:

```python
            except Exception as exc:
                log.debug("AD: не удалось прочитать displayName: %s", exc)
```

Строка ~67 (сервер недоступен). Было:

```python
    except Exception:
        return None  # сервер AD недоступен — вход через AD просто не сработает
```

Стало:

```python
    except Exception as exc:
        log.warning("AD недоступен (%s): %s", settings.AD_SERVER, exc)
        return None  # вход через AD просто не сработает, локальный пароль продолжает работать
```

Строка ~102 (поиск почты по ФИО). Было:

```python
    except Exception:
        return None
```

Стало:

```python
    except Exception as exc:
        log.warning("AD: поиск почты по ФИО не удался: %s", exc)
        return None
```

- [ ] **Step 8: Места 9–12 из 13 — чтение почты (`backend/app/integrations/mail_reader.py`)**

Добавить в начало файла (после существующих импортов):

```python
import logging

log = logging.getLogger("portal.mail")
```

Строка ~73 (проверка доступа к ящику). Было:

```python
    except Exception as exc:
        return {"ok": False, "status": f"Нет доступа к ящику: {exc.__class__.__name__}: {exc}"}
```

Стало:

```python
    except Exception as exc:
        log.warning("Нет доступа к ящику %s: %s", settings.MAIL_IMAP_USER, exc)
        return {"ok": False, "status": f"Нет доступа к ящику: {exc.__class__.__name__}: {exc}"}
```

Строка ~84 (декодирование заголовка). Было:

```python
    except Exception:
        return value
```

Стало:

```python
    except Exception as exc:
        log.debug("Заголовок письма не декодировался: %s", exc)
        return value
```

Строка ~221 (разбор пары билетов). Было:

```python
        except Exception:
            pass  # не разобрали пару — оставляем в порядке получения
```

Стало:

```python
        except Exception as exc:
            log.warning("Не разобрали пару билетов, оставляем в порядке получения: %s", exc)
```

Строка ~268 (пометка писем прочитанными). Было:

```python
        except Exception:
            pass
```

Стало:

```python
        except Exception as exc:
            log.warning("Не удалось пометить письма прочитанными: %s", exc)
```

- [ ] **Step 9: Место 13 из 13 — 1С:ЗУП (`backend/app/integrations/onec_zup.py`, строка ~112)**

Добавить в начало файла (после существующих импортов):

```python
import logging

log = logging.getLogger("portal.onec")
```

Было:

```python
    except Exception as exc:  # сеть, таймаут, неверный ответ
```

Стало (добавить первой строкой внутри блока, остальное тело не трогать):

```python
    except Exception as exc:  # сеть, таймаут, неверный ответ
        log.warning("1С: сбой создания командировки: %s", exc)
```

- [ ] **Step 10: Игнор журналов в git — `.gitignore`**

Найти:

```
# Служебное
*.log
```

Заменить на:

```
# Служебное
*.log
logs/
backups/
```

- [ ] **Step 11: Проверить, что сервер поднимается и журнал появился**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' -c "import app.main; from app.core.logs import LOG_FILE; print('журнал:', LOG_FILE, LOG_FILE.exists())"`
Expected: без исключений, в конце `журнал: ...\backend\logs\portal.log True`.

- [ ] **Step 12: Регрессия — существующие тесты зелёные**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; foreach ($t in 'test_validation.py','test_finalize.py','test_visibility.py','test_module3.py') { & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' $t }`
Expected: в каждом `FAIL=0`.

- [ ] **Step 13: Коммит**

```bash
git add backend/app/core/logs.py backend/app/main.py backend/app/services/notify.py backend/app/services/pdf_service.py backend/app/integrations/active_directory.py backend/app/integrations/mail_reader.py backend/app/integrations/onec_zup.py .gitignore
git commit -m "feat(журнал): технический лог портала + запись в 13 местах молчаливого гашения ошибок"
```

---

## Task 3: Резервные копии

**Files:**
- Create: `backend/app/services/backup.py`
- Modify: `backend/app/core/config.py`, `backend/app/main.py`, `backend/.env`
- Test: `backend/test_backup.py`

**Interfaces:**
- Consumes: `app.core.logs.setup_logging()`, `app.core.logs.LOG_FILE` (Task 2).
- Produces: `make_backup(dest: Path | None = None) -> Path`, `cleanup(keep: int | None = None, dest: Path | None = None) -> int`, `run_backup() -> Path | None`, `start_backup_thread() -> None`, константы `BACKEND_DIR`, `ROOT_DIR`, функция `_db_path() -> Path`.

- [ ] **Step 1: Настройки — `backend/app/core/config.py`**

Вставить перед строкой `model_config = SettingsConfigDict(...)`:

```python
    # --- Резервные копии (база + документы заявок) ---
    # Копия кладётся в отдельный каталог с меткой времени: backups/2026-07-27_1830/.
    # Работает фоновой задачей внутри портала: планировщик Windows недоступен (нет прав
    # администратора). Сбой копирования никогда не роняет портал — только запись в журнал.
    BACKUP_ENABLED: bool = True
    BACKUP_DIR: str = ""                # пусто = <корень проекта>/backups
    BACKUP_KEEP: int = 14               # сколько копий хранить
    BACKUP_INTERVAL_HOURS: int = 24     # как часто делать копию
    BACKUP_EXTRA_DIR: str = ""          # запасной каталог (сетевая папка); пусто = не дублировать
```

- [ ] **Step 2: Написать падающий тест — `backend/test_backup.py`**

```python
# -*- coding: utf-8 -*-
"""Тесты резервного копирования и технического журнала. Запуск: python test_backup.py"""
import io, logging, shutil, sqlite3, sys, tempfile
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from app.core.logs import setup_logging, LOG_FILE
from app.services import backup as bk

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

# Работаем ТОЛЬКО во временных каталогах — реальные база и копии не затрагиваются.
tmp = Path(tempfile.mkdtemp(prefix="portal_backup_"))
tmp2 = Path(tempfile.mkdtemp(prefix="portal_cleanup_"))

print("=== 1. Копия делается ===")
out = bk.make_backup(dest=tmp)
db_copy = out / bk._db_path().name
check("каталог копии создан", out.is_dir(), out)
check("файл базы скопирован", db_copy.is_file())
tables = 0
try:
    con = sqlite3.connect(str(db_copy))
    tables = con.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
    con.close()
except Exception as exc:
    print(f"    (ошибка чтения копии: {exc})")
check("копия базы открывается и содержит таблицы", tables > 0, tables)
storage_exists = (bk.BACKEND_DIR / "storage").is_dir()
check("документы заархивированы", (out / "storage.zip").is_file() or not storage_exists)

print("=== 2. Чистка оставляет ровно 14 копий ===")
for i in range(1, 17):
    (tmp2 / f"2026-07-{i:02d}_1200").mkdir()
removed = bk.cleanup(keep=14, dest=tmp2)
left = sorted(p.name for p in tmp2.iterdir())
check("удалено 2 самых старых", removed == 2, removed)
check("осталось 14", len(left) == 14, len(left))
check("удалены именно старые", left[0] == "2026-07-03_1200", left[0])

print("=== 3. Журнал пишется в файл ===")
setup_logging()
logging.getLogger("portal.test").warning("проверка журнала")
for h in logging.getLogger().handlers:
    h.flush()
text = LOG_FILE.read_text(encoding="utf-8") if LOG_FILE.exists() else ""
check("строка попала в portal.log", "проверка журнала" in text)

shutil.rmtree(tmp, ignore_errors=True)
shutil.rmtree(tmp2, ignore_errors=True)
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
```

- [ ] **Step 3: Запустить тест — должен упасть**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_backup.py`
Expected: падение с `ModuleNotFoundError: No module named 'app.services.backup'`.

- [ ] **Step 4: Создать `backend/app/services/backup.py`**

```python
"""Резервные копии: база заявок и документы (PDF-билеты, «Титулы»).

Одна копия — каталог с меткой времени:
    backups/2026-07-27_1830/mfo.db
    backups/2026-07-27_1830/storage.zip

База копируется ШТАТНЫМ механизмом sqlite3, а не как обычный файл: копировать файл
живой базы нельзя — можно получить битую копию.

Сбой копирования никогда не роняет портал: пишем в журнал и работаем дальше.

Ручной запуск (из папки backend):
    .venv\\Scripts\\python.exe -m app.services.backup
"""
import logging
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from app.core.config import settings

log = logging.getLogger("portal.backup")

BACKEND_DIR = Path(__file__).resolve().parents[2]   # ...\backend
ROOT_DIR = BACKEND_DIR.parent                       # корень проекта


def _db_path() -> Path:
    """Путь к файлу базы из DATABASE_URL (sqlite:///./mfo.db → backend/mfo.db).

    Считаем от каталога backend, а не от текущего: сервер и ручной запуск могут
    стартовать из разных мест.
    """
    url = settings.DATABASE_URL
    if not url.startswith("sqlite"):
        raise RuntimeError("Копирование сделано для SQLite. При переходе на PostgreSQL "
                           "копии делаются средствами самой СУБД (pg_dump).")
    raw = url.split("///", 1)[1]
    p = Path(raw)
    return p if p.is_absolute() else (BACKEND_DIR / raw).resolve()


def _backup_root() -> Path:
    return Path(settings.BACKUP_DIR) if settings.BACKUP_DIR else ROOT_DIR / "backups"


def make_backup(dest: Path | None = None) -> Path:
    """Делает одну копию (база + документы). Возвращает каталог копии.

    dest — куда класть (нужно тестам); без него берётся настройка BACKUP_DIR.
    """
    root = Path(dest) if dest else _backup_root()
    out = root / datetime.now().strftime("%Y-%m-%d_%H%M")
    out.mkdir(parents=True, exist_ok=True)

    src = _db_path()
    src_con = sqlite3.connect(str(src))
    dst_con = sqlite3.connect(str(out / src.name))
    try:
        src_con.backup(dst_con)      # безопасная копия живой базы
    finally:
        dst_con.close()
        src_con.close()

    storage = BACKEND_DIR / "storage"
    if storage.is_dir():
        shutil.make_archive(str(out / "storage"), "zip", str(storage))

    if settings.BACKUP_EXTRA_DIR:
        try:
            shutil.copytree(out, Path(settings.BACKUP_EXTRA_DIR) / out.name, dirs_exist_ok=True)
        except Exception as exc:
            # запасной каталог недоступен — основная копия уже сделана, это не провал
            log.warning("Дубль копии в запасной каталог не удался: %s", exc)
    return out


def cleanup(keep: int | None = None, dest: Path | None = None) -> int:
    """Удаляет самые старые копии сверх keep. Возвращает число удалённых.

    Сортировка по имени каталога = сортировка по времени: формат метки это гарантирует.
    """
    root = Path(dest) if dest else _backup_root()
    if not root.is_dir():
        return 0
    keep = settings.BACKUP_KEEP if keep is None else keep
    dirs = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name)
    old = dirs[:-keep] if keep > 0 else dirs
    for p in old:
        shutil.rmtree(p, ignore_errors=True)
    return len(old)


def run_backup() -> Path | None:
    """Копия + чистка. Все ошибки гасит и пишет в журнал — наружу не выпускает."""
    try:
        out = make_backup()
        removed = cleanup()
        log.info("Резервная копия готова: %s (удалено старых: %d)", out, removed)
        return out
    except Exception:
        log.exception("Резервное копирование не удалось")
        return None


def start_backup_thread() -> None:
    """Фоновая задача: копия сразу при старте, дальше раз в BACKUP_INTERVAL_HOURS."""
    import threading

    def _loop():
        while True:
            run_backup()
            time.sleep(max(1, settings.BACKUP_INTERVAL_HOURS) * 3600)

    threading.Thread(target=_loop, daemon=True, name="backup").start()


if __name__ == "__main__":
    from app.core.logs import setup_logging
    setup_logging()
    result = run_backup()
    print(f"Копия готова: {result}" if result
          else "Копия НЕ сделана — смотри backend/logs/portal.log")
```

- [ ] **Step 5: Запустить тест — должен пройти**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' test_backup.py`
Expected: `ИТОГО: OK=8, FAIL=0`.

- [ ] **Step 6: Запуск копий вместе с порталом — `backend/app/main.py`**

Добавить в конец файла, после обработчика `_start_mail_poller`:

```python
# --- Резервные копии: копия при старте и дальше раз в сутки (настройки BACKUP_* в .env) ---
@app.on_event("startup")
def _start_backup():
    from app.core.config import settings as _s
    if not _s.BACKUP_ENABLED:
        return
    from app.services.backup import start_backup_thread
    start_backup_thread()
```

- [ ] **Step 7: Проверить ручной запуск**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' -m app.services.backup`
Expected: строка `Копия готова: C:\TravelmartIntegration\backups\<дата>_<время>`. Проверить, что в каталоге лежат `mfo.db` и `storage.zip`.

- [ ] **Step 8: Дописать настройки в `backend/.env`**

Добавить в конец файла (значения совпадают со значениями по умолчанию — они нужны, чтобы владелец видел, что можно менять):

```
# --- Резервные копии (база + документы). Пути пустые = каталог backups в корне проекта ---
BACKUP_ENABLED=true
BACKUP_DIR=
BACKUP_KEEP=14
BACKUP_INTERVAL_HOURS=24
# Запасной каталог (сетевая папка) — вписать, когда IT дадут адрес; пусто = не дублировать
BACKUP_EXTRA_DIR=
```

- [ ] **Step 9: Регрессия**

Run: `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; foreach ($t in 'test_backup.py','test_validation.py','test_finalize.py','test_visibility.py','test_module3.py','test_v40.py','test_ticketing.py') { & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' $t }`
Expected: в каждом `FAIL=0`.

- [ ] **Step 10: Коммит**

```bash
git add backend/app/services/backup.py backend/app/core/config.py backend/app/main.py backend/test_backup.py
git commit -m "feat(копии): резервное копирование базы и документов + фоновая задача и ручной запуск"
```

---

## Task 4: README

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: результат задач 1–3 (описывает уже готовое поведение).
- Produces: ничего для кода.

- [ ] **Step 1: Переписать `README.md` целиком**

````markdown
# Портал согласования командировок

Внутренний сервис компании: сотрудник создаёт заявку на командировку, её согласуют
руководитель отдела и генеральный директор, офис-менеджер оформляет билеты, портал сам
готовит отчёт «Титул», отправляет письма и создаёт документ в 1С:ЗУП — оттуда командировка
уходит в СБИС на подписание.

---

## Для владельца

### Как запустить и остановить

Запуск — двойной щелчок по `start_server.bat` в корне проекта. Откроется чёрное окно, в нём
должна появиться строка `Uvicorn running on http://0.0.0.0:8000`. **Это окно закрывать
нельзя** — пока оно открыто, портал работает.

Остановка — закрыть окно.

Портал также запускается сам при вашем входе в систему (ярлык в автозагрузке).
Чтобы он работал без входа в систему, нужны права администратора — это задача IT.

### Где открывается

- С этого же компьютера: `http://localhost:8000`
- С других компьютеров сети: `http://192.168.1.222:8000`

### Что где лежит

| Что | Где |
|---|---|
| Настройки (адреса, пароли, выключатели) | `backend/.env` |
| База заявок | `backend/mfo.db` |
| Документы заявок (билеты, «Титулы») | `backend/storage` |
| Резервные копии | `backups` |
| Технический журнал (сбои) | `backend/logs/portal.log` |
| Документация проекта | `CLAUDE.md`, папка `docs` |

### Резервные копии

Портал делает копию базы и документов при каждом запуске и дальше раз в сутки. Хранятся
последние 14, старые удаляются сами. Настройки — в `backend/.env`, строки `BACKUP_*`.

Сделать копию прямо сейчас (например, перед рискованным изменением) — из папки `backend`:

```
.venv\Scripts\python.exe -m app.services.backup
```

**Восстановление из копии:**

1. Остановить портал (закрыть окно сервера).
2. Взять `mfo.db` из нужного каталога в `backups` и положить в `backend`, заменив существующий.
3. Распаковать `storage.zip` из того же каталога в `backend/storage`, заменив содержимое.
4. Запустить портал.

### Если что-то не работает

**Портал не открывается.** Проверьте, открыто ли чёрное окно сервера. Если оно закрылось —
запустите `start_server.bat` заново и прочитайте, что написано в окне. Если пишет
`[ОШИБКА] Не найден Python проекта` — обратитесь к разработчику.

**Не уходят письма.** Рассылка выключена намеренно: в `backend/.env` стоит
`EMAIL_ENABLED=false`. Письма при этом записываются в журнал заявки, но реально не
отправляются. Чтобы включить — поменять на `true` и перезапустить портал. Отправка на
внешние адреса (не `@medfarmu.ru`) требует разрешения от IT.

**Не создаётся документ в 1С.** Смотрите `backend/logs/portal.log` — там будет строка с
`portal.onec` и причиной. Проверьте в `backend/.env` настройки `ONEC_*` — доступен ли адрес
базы и верна ли учётная запись.

### Что читать дальше

- `CLAUDE.md` — правила проекта, история решений, договорённости.
- `docs/Карта функционала (рабочий список).md` — что готово, что нет, что заблокировано.
- `docs/Открытые вопросы (приёмка проекта).md` — что нужно уточнить у коллег и IT.
- `docs/Аудит кода (узкие места).md` — известные риски.
- `docs/Corteos API — ориентир и вопросы.md` — что нужно для интеграции с сервисом билетов.

---

## Для программиста

### Стек

Backend — Python 3.12 + FastAPI + SQLAlchemy, база SQLite (файл). Frontend — React +
TypeScript + Ant Design, собирается в статику, которую отдаёт тот же сервер. Документы —
`openpyxl` (Excel) и `pdfplumber` (PDF). Внешние системы — 1С:ЗУП по HTTP-сервису,
почта по SMTP/IMAP, Active Directory по LDAP.

### Структура

```
backend/app/
  api/           эндпоинты (auth, requests, files)
  core/          конфиг, безопасность, журнал
  models/        таблицы БД
  services/      бизнес-логика: workflow, лимиты, письма, PDF, Excel, финализация, копии
  integrations/  1С:ЗУП, Active Directory, чтение почты, заглушка Corteos
frontend/src/    страницы и компоненты интерфейса
templates/       Excel-шаблоны
docs/            документация, спеки и планы (docs/superpowers/)
```

### Окружение и запуск

```
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Зависимости — `backend/requirements.txt`. Пересборка интерфейса после правок фронтенда:
`cd frontend && npm run build`.

### Тесты

Отдельные скрипты (не pytest), каждый печатает счётчик `OK/FAIL` и возвращает код возврата:

```
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'
foreach ($t in 'test_backup.py','test_validation.py','test_finalize.py','test_visibility.py','test_module3.py','test_v40.py','test_ticketing.py') {
    & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' $t
}
```

Тесты работают на рабочей базе и убирают за собой созданные заявки. `test_backup.py`
работает во временных каталогах и реальные данные не трогает.

### Известные ограничения

- **SQLite вместо PostgreSQL.** Один писатель одновременно. Не включать авточтение почты
  вместе с реальной нагрузкой — будут ошибки блокировки.
- **Структура базы правится вручную** (`ALTER TABLE` в `main.py`) вместо миграций Alembic.
  Ошибки теперь видны в журнале, но механизм остаётся временным.
- **Рассылка писем выключена** (`EMAIL_ENABLED=false`), **авточтение почты выключено**
  (`MAIL_IMAP_ENABLED=false`) — ждут доступов от IT.
- **Вход без Active Directory** (`AD_ENABLED=false`): код написан, ждёт данных от IT.
  Пока штатные учётки заводятся автоматически при старте с общим временным паролем
  (`DEFAULT_USER_PASSWORD`) — до выхода в сеть это надо закрыть.
- **Портал работает по HTTP**, без шифрования.
````

- [ ] **Step 2: Проверить, что описанное соответствует действительности**

Пройти по README и проверить каждый путь и команду: `start_server.bat` запускается,
`backend/logs/portal.log` существует, `backups` создаётся, ручной запуск копии работает,
перечисленные файлы документации существуют.
Expected: расхождений нет. Если есть — править README, а не подгонять реальность.

- [ ] **Step 3: Коммит**

```bash
git add README.md
git commit -m "docs(readme): инструкция для владельца и для программиста вместо заглушки"
```

---

## Self-Review

**Покрытие спеки:**
- Раздел 1 (запуск) → Task 1 полностью, включая проверку понятного сообщения об ошибке.
- Раздел 2 (копии) → Task 3: структура копии, sqlite-механизм, `cleanup`, поток, ручной запуск, 5 настроек, запасной каталог, восстановление (описано в README, Task 4).
- Раздел 3 (журнал) → Task 2: модуль, вызов при старте, все 13 мест поимённо, запрет на пароли, `.gitignore`.
- Раздел 4 (README) → Task 4: обе части, все перечисленные пункты.
- Проверка из спеки → Task 3 Step 2 (три сценария: копия, чистка, журнал) + регрессия в Task 2 Step 12 и Task 3 Step 9.
- `.gitignore` для `backups/` попал в Task 2 Step 10 (вместе с `logs/`) — раньше, чем создаётся каталог копий. Это верный порядок.

**Скан заглушек:** «TBD/TODO» нет; в каждом шаге, меняющем код, приведён полный код «было/стало».

**Согласованность имён:** `setup_logging`/`LOG_FILE` определены в Task 2 и используются в Task 3 (модуль копий, тест). `make_backup(dest=)`, `cleanup(keep=, dest=)`, `_db_path()`, `BACKEND_DIR` определены в Task 3 Step 4 и используются в тесте из Task 3 Step 2 — имена совпадают. `start_backup_thread()` определён там же и вызывается в Step 6.

**Счёт мест гашения:** 13 = main.py 2 + notify.py 1 + pdf_service.py 1 + active_directory.py 4 + mail_reader.py 4 + onec_zup.py 1. Сходится с замером по коду.

**Замеченное при написании плана:** мини-миграции падают при КАЖДОМ старте (колонка уже существует) — прямая запись предупреждения залила бы журнал мусором. В Task 2 Step 3 это учтено: «колонка уже есть» пишется как отладка, всё остальное — как предупреждение.
