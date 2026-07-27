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

    Копия сначала собирается во временном каталоге «<метка>.part» и только по
    завершении переименовывается в «<метка>» — если процесс прервётся посреди
    работы (второй одновременный запуск портала, отключение питания), в
    backups останется недописанный «.part», а не каталог, похожий на целую
    копию. BACKUP_NAME_RE такие каталоги не пропускает — ни cleanup(), ни
    восстановление их не увидят.
    """
    root = Path(dest) if dest else _backup_root()
    name = datetime.now().strftime("%Y-%m-%d_%H%M")
    part = root / f"{name}.part"
    final = root / name
    if part.exists():
        shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True, exist_ok=True)

    src = _db_path()
    src_con = sqlite3.connect(str(src))
    dst_con = sqlite3.connect(str(part / src.name))
    try:
        src_con.backup(dst_con)      # безопасная копия живой базы
    finally:
        dst_con.close()
        src_con.close()

    storage = BACKEND_DIR / "storage"
    if storage.is_dir():
        shutil.make_archive(str(part / "storage"), "zip", str(storage))

    if settings.BACKUP_EXTRA_DIR:
        try:
            shutil.copytree(part, Path(settings.BACKUP_EXTRA_DIR) / name, dirs_exist_ok=True)
        except Exception as exc:
            # запасной каталог недоступен — основная копия уже сделана, это не провал
            log.warning("Дубль копии в запасной каталог не удался: %s", exc)

    if final.exists():
        shutil.rmtree(final, ignore_errors=True)   # два запуска в одну минуту — берём последний
    part.rename(final)
    return final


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
    """Копия + чистка. Все ошибки гасит и пишет в журнал — наружу не выпускает.

    Копирует ВСЕГДА, без проверки возраста — эту проверку делает только стартовая
    копия в start_backup_thread().
    """
    try:
        out = make_backup()
        removed = cleanup()
        log.info("Резервная копия готова: %s (удалено старых: %d)", out, removed)
        return out
    except Exception:
        log.exception("Резервное копирование не удалось")
        return None


def _latest_backup_age_hours(dest: Path | None = None) -> float | None:
    """Возраст самой свежей копии в часах. None — копий ещё нет.

    Возраст берём из МЕТКИ ВРЕМЕНИ В ИМЕНИ каталога (формат ГГГГ-ММ-ДД_ЧЧММ), а не
    из времени файла — так надёжнее переживает копирование/перенос каталога.
    """
    root = Path(dest) if dest else _backup_root()
    if not root.is_dir():
        return None
    names = [p.name for p in root.iterdir() if p.is_dir() and BACKUP_NAME_RE.match(p.name)]
    if not names:
        return None
    latest = datetime.strptime(max(names), "%Y-%m-%d_%H%M")
    return (datetime.now() - latest).total_seconds() / 3600


def start_backup_thread() -> None:
    """Фоновая задача: копия при старте (если свежей нет), дальше раз в BACKUP_INTERVAL_HOURS.

    Стартовая копия ПРОПУСКАЕТСЯ, если самая свежая копия моложе BACKUP_INTERVAL_HOURS —
    иначе частые перезапуски портала за день вытеснили бы всю глубину хранения (BACKUP_KEEP).
    Ручной запуск (`python -m app.services.backup`) и прямой вызов run_backup() эту проверку
    не проходят — копируют всегда.
    """
    import threading

    def _loop():
        age = _latest_backup_age_hours()
        if age is not None and age < settings.BACKUP_INTERVAL_HOURS:
            log.info("Стартовая копия пропущена: самой свежей копии %.1f ч (интервал %d ч)",
                      age, settings.BACKUP_INTERVAL_HOURS)
        else:
            run_backup()
        while True:
            time.sleep(max(1, settings.BACKUP_INTERVAL_HOURS) * 3600)
            run_backup()

    threading.Thread(target=_loop, daemon=True, name="backup").start()


if __name__ == "__main__":
    from app.core.logs import setup_logging
    setup_logging()
    result = run_backup()
    print(f"Копия готова: {result}" if result
          else "Копия НЕ сделана — смотри backend/logs/portal.log")
