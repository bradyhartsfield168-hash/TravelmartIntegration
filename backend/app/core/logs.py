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

    # uvicorn по умолчанию не пускает свои записи в общий журнал (propagate=False),
    # из-за чего ошибки самого сервера (в т.ч. ответы 500) в файл не попадали.
    logging.getLogger("uvicorn").propagate = True

    return LOG_FILE
