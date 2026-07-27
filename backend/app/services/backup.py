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
import re
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from app.core.config import settings

log = logging.getLogger("portal.backup")

BACKEND_DIR = Path(__file__).resolve().parents[2]   # ...\backend
ROOT_DIR = BACKEND_DIR.parent                       # корень проекта

BACKUP_NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{4}$")  # формат метки времени копии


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
    Трогает только каталоги нашего формата (ГГГГ-ММ-ДД_ЧЧММ) — посторонние папки
    в каталоге копий не трогаем никогда. keep <= 0 значит «хранить все» — ничего
    не удаляется, каким бы старым ни было содержимое.
    """
    root = Path(dest) if dest else _backup_root()
    if not root.is_dir():
        return 0
    keep = settings.BACKUP_KEEP if keep is None else keep
    if keep <= 0:
        return 0
    dirs = sorted((p for p in root.iterdir() if p.is_dir() and BACKUP_NAME_RE.match(p.name)),
                  key=lambda p: p.name)
    old = dirs[:-keep]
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
