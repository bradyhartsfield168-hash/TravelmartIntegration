"""Главный файл сервера. Запуск (из папки backend):
    python -m uvicorn app.main:app --reload --port 8000
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.models.db import Base, engine
from app.api import auth, requests as requests_api, files as files_api

# Создаём таблицы, если их ещё нет (для старта достаточно; позже — миграции Alembic)
Base.metadata.create_all(bind=engine)

# Мини-миграция: добавляем новые колонки в уже существующую базу (SQLite не умеет
# делать это через create_all). Если колонка уже есть — просто идём дальше.
from sqlalchemy import text as _sql_text  # noqa: E402

def _safe_exec(conn, sql: str):
    try:
        conn.execute(_sql_text(sql))
        conn.commit()
    except Exception:
        pass


with engine.connect() as _conn:
    _safe_exec(_conn, "ALTER TABLE requests ADD COLUMN notify_overrides JSON")
    # Этап офис-менеджера исключён из цепочки (ТЗ v2.5): старые заявки на этом
    # этапе переводим в HR, чтобы они не «зависли».
    _safe_exec(_conn, "UPDATE requests SET stage='hr_processing' WHERE stage='office_manager'")
    # --- Цепочка ТЗ v4.0: новые колонки заявки + перевод старого этапа ---
    for _col in (
        "employee_id INTEGER", "dept_head_name VARCHAR(200)", "dept_head_email VARCHAR(200)",
        "trip_composition VARCHAR(30)", "transport_type VARCHAR(20)", "transport_class VARCHAR(30)",
        "transport_cost FLOAT", "accommodation_cost FLOAT", "over_limit_comment TEXT",
        "limit_result JSON",
    ):
        _safe_exec(_conn, f"ALTER TABLE requests ADD COLUMN {_col}")
    # Старые заявки с этапа админ. отдела переводим на руководителя отдела.
    _safe_exec(_conn, "UPDATE requests SET stage='dept_head_review' WHERE stage='admin_review'")

# Заводим штатных пользователей (регистрации в сервисе нет — см. services/seed.py)
from app.models.db import SessionLocal  # noqa: E402
from app.services.seed import seed_users, seed_employees  # noqa: E402

with SessionLocal() as _db:
    seed_users(_db)
    seed_employees(_db)  # справочник сотрудников из выгрузок 1С (если пуст)

app = FastAPI(
    title="Сервис согласования командировок",
    description="Внутренний сервис (домен mfo.local): согласование заявок, оформление билетов, отчёты для HR.",
    version="0.1.0",
)

# Разрешаем запросы от интерфейса (React на другом порту при разработке)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://mfo.local"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(requests_api.router)
app.include_router(files_api.router)


@app.get("/api/health")
def health():
    """Проверка, что сервер жив."""
    return {"status": "ok"}
