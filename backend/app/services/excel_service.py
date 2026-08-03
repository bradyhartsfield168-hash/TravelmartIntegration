"""Формирование Excel-отчёта «Титул» по готовому шаблону (Фаза 2 + ТЗ v4.0).

ТЗ v4.0 (14.07): отчёт UCMS ИСКЛЮЧЁН. Формируется ОДИН единый «Титул» нового формата —
одинаковый для МФД и МФО, отличие только в шапке (E2 = «МФД» или «МФО»).

Правила (CLAUDE.md, раздел 6.5):
- суточные: берутся из справочника лимитов («Справочник → Лимиты», по умолчанию 700 ₽
  по РФ); заграница отложена до образца билета;
- количество суток = дата прибытия − дата выбытия + 1;
- отметка об оплате = суточные × суток (в шаблоне это формула — оставляем её).

Новый формат «Титула» (проверено по образцу «Титут_про_макс.xlsx» 2026-07-16),
лист-эталон «МФД», данные в строке 4:
  B2:D2 «Командировки» · E2:G2 «МФД»/«МФО» (тип) · H2:I2 «Сведения о поездке»;
  заголовки (строка 3): B ФИО · C дата выбытия · D дата прибытия · E кол-во суток ·
    F размер суточных · G отметка об оплате · H страна, город назначения · I цель поездки;
  данные (строка 4): B4..I4.
"""
from datetime import date, datetime
from pathlib import Path

import openpyxl
from fastapi import HTTPException, status

from app.services.pdf_service import TripDates

# Папки: backend/ — базовая, шаблоны лежат в корне проекта (/templates)
BACKEND_DIR = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = BACKEND_DIR.parent / "templates"
STORAGE_DIR = BACKEND_DIR / "storage"

# Единый новый «Титул» (ТЗ v4.0). Лист-эталон нового формата — «МФД».
TEMPLATE_TITUL = TEMPLATES_DIR / "Титул (новый единый).xlsx"
TITUL_SHEET = "МФД"   # берём этот лист как эталон нового формата для ОБОИХ типов

DATE_FORMAT = "DD.MM.YYYY"
MONEY_FORMAT = "#,##0.00"


def _fio_title(passenger: str | None, fallback: str) -> str:
    """«МУРАШОВА ЯНА АЛЕКСАНДРОВНА» → «Мурашова Яна Александровна»."""
    raw = (passenger or fallback).strip()
    return " ".join(part.capitalize() for part in raw.split())


def _keep_only_sheet(wb, title: str):
    for ws in list(wb.worksheets):
        if ws.title != title:
            wb.remove(ws)


def _set_date(ws, coord: str, value: date):
    ws[coord] = datetime(value.year, value.month, value.day)
    ws[coord].number_format = DATE_FORMAT


def generate_reports(req, trip: TripDates, trip_type: str, purpose: str,
                     out_dir: Path, allowance: int) -> list[tuple[str, Path]]:
    """Заполняет шаблон «Титула» и сохраняет готовый файл.

    ТЗ v4.0: единый «Титул» нового формата для обоих типов (МФД/МФО), UCMS не формируется.
    Возвращает список (вид файла, путь): [("титул", ...)].
    """
    if trip_type not in ("МФД", "МФО"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Тип командировки должен быть МФД или МФО")
    if not TEMPLATE_TITUL.exists():
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                            f"Не найден шаблон: {TEMPLATE_TITUL.name} (папка templates)")

    fio = _fio_title(trip.passenger, req.employee_name)
    out_dir.mkdir(parents=True, exist_ok=True)

    # --- Единый «Титул» (новый формат, лист-эталон «МФД» — для обоих типов) ---
    wb = openpyxl.load_workbook(TEMPLATE_TITUL)
    if TITUL_SHEET not in wb.sheetnames:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                            f"В шаблоне «Титул» нет листа-эталона «{TITUL_SHEET}»")
    ws = wb[TITUL_SHEET]
    row = 4
    ws["E2"] = trip_type                     # шапка: МФД / МФО — единственное отличие типов
    ws[f"B{row}"] = fio
    _set_date(ws, f"C{row}", trip.date_departure)
    _set_date(ws, f"D{row}", trip.date_arrival)
    ws[f"E{row}"] = trip.days
    ws[f"F{row}"] = allowance
    ws[f"F{row}"].number_format = MONEY_FORMAT
    # отметка об оплате = суточные × суток (формула, как в шаблоне)
    ws[f"G{row}"] = f"=F{row}*E{row}"
    ws[f"G{row}"].number_format = MONEY_FORMAT
    ws[f"H{row}"] = trip.destination_city    # страна, город назначения
    ws[f"I{row}"] = purpose                   # цель поездки (выбрал сотрудник при создании)
    _keep_only_sheet(wb, TITUL_SHEET)
    ws.title = trip_type                      # лист называем по типу, чтобы не путать
    titul_path = out_dir / f"Титул — заявка №{req.id}.xlsx"
    wb.save(titul_path)
    return [("титул", titul_path)]


def store_titul(db, req, trip, trip_type: str, purpose: str) -> Path:
    """Формирует «Титул» и сохраняет файл-запись (заменяя старую). Возвращает путь к файлу."""
    from sqlalchemy import select
    from app.models.models import FileRecord
    out_dir = STORAGE_DIR / "requests" / str(req.id)
    from app.services.limits import per_diem
    generated = generate_reports(req, trip, trip_type, purpose, out_dir, per_diem(db))
    titul_path = generated[0][1]
    for rec in db.scalars(select(FileRecord).where(
            FileRecord.request_id == req.id,
            FileRecord.file_type == FileRecord.EXCEL_TITUL)).all():
        # Имя файла зависит только от номера заявки, поэтому повторное формирование
        # «Титула» пишет ПО ТОМУ ЖЕ пути. Удалять его нельзя — снесли бы файл,
        # который только что создали, и запись повисла бы на пустом месте.
        if Path(rec.path) != titul_path:
            Path(rec.path).unlink(missing_ok=True)
        db.delete(rec)
    db.add(FileRecord(request_id=req.id, file_type=FileRecord.EXCEL_TITUL,
                      path=str(titul_path), original_name=titul_path.name))
    req.trip_type = trip_type
    return titul_path
