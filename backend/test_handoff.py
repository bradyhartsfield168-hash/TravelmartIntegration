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
