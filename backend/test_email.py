# -*- coding: utf-8 -*-
"""Проверка отправки почты (Фаза 3). Запуск из папки backend:

    python test_email.py адрес@получателя.ru

Перед запуском в backend/.env должны быть заполнены:
    EMAIL_ENABLED=true
    SMTP_PASSWORD=<пароль приложения Яндекса>
"""
import sys

sys.stdout.reconfigure(encoding="utf-8")

from app.core.config import settings
from app.services.notify import _send_now

if len(sys.argv) < 2:
    print("Укажите адрес получателя: python test_email.py адрес@почты.ru")
    sys.exit(1)

to = sys.argv[1]
print(f"Отправляю тестовое письмо: {settings.SMTP_USER} → {to} "
      f"через {settings.SMTP_HOST}:{settings.SMTP_PORT} ...")
status = _send_now(
    to,
    "Тест: сервис согласования командировок",
    "Это тестовое письмо — отправка почты из сервиса работает.\n"
    "Открыть заявку: http://localhost:5173/requests/1",
)
print("Результат:", status)
