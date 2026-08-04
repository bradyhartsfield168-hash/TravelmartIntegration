"""Главный файл сервера. Запуск (из папки backend):
    python -m uvicorn app.main:app --reload --port 8000
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import logging

from app.core.logs import setup_logging
from app.models.db import Base, engine
from app.api import (auth, requests as requests_api, files as files_api,
                     employees as employees_api, admin as admin_api, limits as limits_api)

setup_logging()
log = logging.getLogger("portal.main")

# Создаём таблицы, если их ещё нет (для старта достаточно; позже — миграции Alembic)
Base.metadata.create_all(bind=engine)

# Мини-миграция: добавляем новые колонки в уже существующую базу (SQLite не умеет
# делать это через create_all). Если колонка уже есть — просто идём дальше.
from sqlalchemy import text as _sql_text  # noqa: E402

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


with engine.connect() as _conn:
    _safe_exec(_conn, "ALTER TABLE requests ADD COLUMN notify_overrides JSON")
    _safe_exec(_conn, "ALTER TABLE users ADD COLUMN last_login_at DATETIME")
    # Предупреждение: этап оформления билетов офис-менеджером — часть цепочки
    # по схеме-«мостику» TravelMart, автоматической миграцией сгонять с него заявки нельзя!
    # --- Цепочка ТЗ v4.0: новые колонки заявки ---
    for _col in (
        "employee_id INTEGER", "dept_head_name VARCHAR(200)", "dept_head_email VARCHAR(200)",
        "trip_composition VARCHAR(30)", "transport_type VARCHAR(20)", "transport_class VARCHAR(30)",
        "transport_cost FLOAT", "accommodation_cost FLOAT", "over_limit_comment TEXT",
        "limit_result JSON",
        "booking_fact JSON", "fact_over_limit_comment TEXT",
        # Корпоративное такси (03.08.2026)
        "taxi_wanted BOOLEAN DEFAULT 0", "taxi_user_id VARCHAR(64)", "taxi_org VARCHAR(20)",
        "taxi_limit_id VARCHAR(64)", "taxi_status VARCHAR(30) DEFAULT 'не требуется'",
        "taxi_error TEXT", "taxi_orders JSON",
    ):
        _safe_exec(_conn, f"ALTER TABLE requests ADD COLUMN {_col}")
    # Уникальность № командировки с сайта (NULL разрешён многократно — частичный индекс).
    # Если в текущей базе уже есть дубли — индекс не создастся (ошибку глотаем),
    # останется прикладная проверка в create_request.
    # Класс машины корпоративного такси — в нормах (03.08.2026)
    # Намеренно БЕЗ значения по умолчанию: пусто означает «ещё не задавали», и заполнение
    # при старте (seed_limits) проставит нужное каждой категории. С DEFAULT 'econom' все
    # категории молча получили бы эконом, включая руководство.
    _safe_exec(_conn, "ALTER TABLE limit_rules ADD COLUMN taxi_classes VARCHAR(200)")
    _safe_exec(_conn, "CREATE UNIQUE INDEX IF NOT EXISTS ux_requests_external_id "
                      "ON requests(external_id) WHERE external_id IS NOT NULL")

# Заводим штатных пользователей (регистрации в сервисе нет — см. services/seed.py)
from app.models.db import SessionLocal  # noqa: E402
from app.services.seed import seed_users, seed_employees, seed_limits  # noqa: E402

with SessionLocal() as _db:
    seed_users(_db)
    seed_employees(_db)  # справочник сотрудников из выгрузок 1С (если пуст)
    seed_limits(_db)     # нормы командировочных расходов и суточные (если пусты)

app = FastAPI(
    title="Сервис согласования командировок",
    description="Внутренний сервис (домен mfo.local): согласование заявок, оформление билетов, отчёты для HR.",
    version="0.1.0",
)

# Разрешаем запросы от интерфейса (React на другом порту при разработке).
# В боевом режиме интерфейс отдаёт сам сервер (см. ниже) — тогда CORS не нужен вовсе.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173",
                   "http://portal.mfo.local", "http://portal.mfo.local:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(requests_api.router)
app.include_router(files_api.router)
app.include_router(employees_api.router)
app.include_router(admin_api.router)
app.include_router(limits_api.router)


# --- Фоновое авточтение почты (Путь 1): № командировки + PDF-билеты из писем TravelMart ---
# Запускается ТОЛЬКО при MAIL_IMAP_ENABLED=true (после получения доступа к ящику от IT).
# Отдельный поток-демон опрашивает ящик раз в MAIL_POLL_SECONDS и подставляет данные в заявки.
@app.on_event("startup")
def _start_mail_poller():
    from app.core.config import settings as _s
    if not _s.MAIL_IMAP_ENABLED:
        return
    import threading, time

    def _loop():
        from app.integrations.mail_reader import poll_and_attach
        while True:
            try:
                with SessionLocal() as db:
                    poll_and_attach(db, mark_seen=True)
            except Exception:
                log.exception("Сбой авточтения почты")  # сервер не роняем, но след остаётся
            time.sleep(max(30, _s.MAIL_POLL_SECONDS))

    threading.Thread(target=_loop, daemon=True, name="mail-poller").start()


# --- Фоновое чтение брони у Демлинка (платформа Corteos) ---
# Запускается ТОЛЬКО при CORTEOS_ENABLED=true (после получения доступов от партнёра).
# Опрашиваем изменения сами — приём их сигнала на наш адрес не нужен, а значит не нужны
# ни внешний статический IP, ни HTTPS, ни заявка в IT.
@app.on_event("startup")
def _start_corteos_poller():
    from app.core.config import settings as _s
    if not _s.CORTEOS_ENABLED:
        return
    import threading, time

    def _loop():
        from app.services.booking_sync import poll_and_apply
        while True:
            try:
                with SessionLocal() as db:
                    poll_and_apply(db)
            except Exception:
                log.exception("Сбой чтения брони у поставщика")  # сервер не роняем
            time.sleep(max(60, _s.CORTEOS_POLL_SECONDS))

    threading.Thread(target=_loop, daemon=True, name="corteos-poller").start()


# --- Фоновое чтение поездок на такси ---
# Включается только при TAXI_ENABLED=true. Поток-демон: его сбой не роняет портал.
@app.on_event("startup")
def _start_taxi_poller():
    from app.core.config import settings as _s
    if not _s.TAXI_ENABLED:
        return
    import threading, time

    def _loop():
        from app.services.taxi_rides import poll_and_store
        while True:
            time.sleep(max(60, _s.TAXI_POLL_SECONDS))
            try:
                with SessionLocal() as db:
                    poll_and_store(db)
            except Exception:
                log.exception("Опрос поездок на такси не удался")  # сервер не роняем

    threading.Thread(target=_loop, daemon=True, name="taxi-poller").start()


@app.get("/api/health")
def health():
    """Проверка, что сервер жив. Заодно отдаёт признаки для страницы входа
    (без авторизации — она вызывается ДО входа): адрес корпоративного портала,
    пусто = подсказку про переход не показывать."""
    from app.core.config import settings

    return {"status": "ok", "portal_url": settings.PORTAL_URL}


# --- Боевой режим: сервер сам отдаёт собранный интерфейс (frontend/dist) ---
# Собрать интерфейс: (из папки frontend) npm run build. После этого весь сайт
# доступен по одному адресу (например http://portal.mfo.local) без запуска
# «npm run dev» — это и есть переезд с localhost на домен компании.
from pathlib import Path  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402

_FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"

if _FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=_FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def _spa(full_path: str):
        """Отдаёт файлы интерфейса; для страниц (/requests/5 и т.п.) — index.html,
        а дальше маршрутом занимается сам React (SPA-fallback)."""
        candidate = (_FRONTEND_DIST / full_path).resolve()
        # защита от выхода за пределы папки dist через «..»
        if (full_path and candidate.is_file()
                and str(candidate).startswith(str(_FRONTEND_DIST.resolve()))):
            return FileResponse(candidate)
        return FileResponse(_FRONTEND_DIST / "index.html")


# --- Резервные копии: копия при старте и дальше раз в сутки (настройки BACKUP_* в .env) ---
@app.on_event("startup")
def _start_backup():
    from app.core.config import settings as _s
    if not _s.BACKUP_ENABLED:
        return
    from app.services.backup import start_backup_thread
    start_backup_thread()
