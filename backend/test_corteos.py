# -*- coding: utf-8 -*-
"""Тесты интеграции с Демлинк (Corteos): разбор ответа, сопоставление, ссылка перехода.
Живых вызовов к партнёру НЕТ — всё на записанных образцах.
Запуск: python test_corteos.py"""
import io, sys
from datetime import date
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa  — поднимает настройки и базу, как в остальных тестах
from app.integrations.corteos import parse_reservation

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

SAMPLE = (Path(__file__).parent / "tests_data" / "corteos" / "reservation_v3.xml").read_text(encoding="utf-8")

print("\n=== 1. Разбор ответа заказа ===")
r = parse_reservation(SAMPLE)
check("наш номер заявки вернулся", r.outer_id == "MFO-42", f"получено {r.outer_id!r}")
check("их номер командировки сохранён", r.trip_number == "7781234", f"получено {r.trip_number!r}")
check("дата выезда", r.fact.date_departure == date(2026, 8, 10), f"получено {r.fact.date_departure}")
check("дата возвращения", r.fact.date_arrival == date(2026, 8, 12), f"получено {r.fact.date_arrival}")
check("город назначения", r.fact.destination_city == "Санкт-Петербург", f"получено {r.fact.destination_city!r}")
check("вид транспорта", r.fact.transport_type == "ж/д", f"получено {r.fact.transport_type!r}")
check("класс", r.fact.transport_class == "купе", f"получено {r.fact.transport_class!r}")
check("стоимость билетов", r.fact.transport_cost == 11800, f"получено {r.fact.transport_cost}")
check("проживание за сутки", r.fact.accommodation_cost == 7200, f"получено {r.fact.accommodation_cost}")
check("билеты вытащены", len(r.pdfs) == 2, f"получено {len(r.pdfs)}")
check("имя файла осмысленное", r.pdfs and r.pdfs[0][0].endswith(".pdf"), f"получено {r.pdfs[:1]}")
check("содержимое раскодировано", r.pdfs and r.pdfs[0][1].startswith(b"%PDF"), "не PDF")

print(f"\nИтого: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
