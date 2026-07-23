"""Файлы заявки (Фаза 2): загрузка PDF-билетов, формирование Excel, скачивание.

Порядок работы HR (раздел 3 CLAUDE.md):
1) загрузить 2 PDF в поля «Отправление» и «Прибытие» (система сама проверит по маршруту
   внутри билетов, какой из них какой — имена и порядок файлов могут быть перепутаны);
2) выбрать тип (МФД / МФО) — формируется единый отчёт «Титул»;
3) система формирует Excel — их можно скачать;
4) после этого HR может закрыть согласование.
"""
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import Request, FileRecord, Stage, User, Role
from app.services.audit import log_action
from app.services.excel_service import generate_reports, STORAGE_DIR
from app.services.notify import plan_email
from app.services.pdf_service import analyze_pair
from app.services.visibility import can_view, viewer_department, request_department

router = APIRouter(prefix="/api/requests", tags=["Файлы и отчёты"])

FILE_TITLES = {
    FileRecord.PDF_DEPARTURE: "PDF-билет: выезд из Москвы (отправление)",
    FileRecord.PDF_ARRIVAL: "PDF-билет: возвращение в Москву (прибытие)",
    FileRecord.EXCEL_TITUL: "Excel-отчёт «Титул»",
}

EXCEL_TYPES = (FileRecord.EXCEL_TITUL,)


class ReportGenIn(BaseModel):
    trip_type: str = Field(pattern="^(МФД|МФО)$")   # что формировать


def _get_request(db: Session, request_id: int) -> Request:
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    return req


def _require_hr_stage(req: Request, user: User):
    # Работа с файлами — только HR (решение пользователя 2026-07-10:
    # директор видит состояние файлов, но сам ничего не загружает)
    if user.role != Role.HR:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Загружать билеты и формировать отчёты может только HR-отдел.")
    if req.stage != Stage.HR_PROCESSING:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Работа с документами доступна только на этапе «Обработка HR-отделом» "
            f"(сейчас этап: «{Stage.TITLES.get(req.stage, req.stage)}»).")


def _request_dir(req: Request) -> Path:
    return STORAGE_DIR / "requests" / str(req.id)


def _safe_name(name: str) -> str:
    """Убираем из имени файла всё, что может сломать путь."""
    return re.sub(r'[\\/:*?"<>|]+', "_", name or "файл.pdf").strip() or "файл.pdf"


def _replace_file_record(db: Session, req: Request, file_type: str, path: Path, original: str):
    """Файл каждого вида у заявки один: старый записываем поверх."""
    old = db.scalars(select(FileRecord).where(
        FileRecord.request_id == req.id, FileRecord.file_type == file_type)).all()
    for rec in old:
        if rec.path != str(path):
            Path(rec.path).unlink(missing_ok=True)
        db.delete(rec)
    db.add(FileRecord(request_id=req.id, file_type=file_type,
                      path=str(path), original_name=original))


def _files_out(db: Session, req: Request) -> list[dict]:
    rows = db.scalars(select(FileRecord).where(FileRecord.request_id == req.id)
                      .order_by(FileRecord.id)).all()
    return [{
        "id": r.id, "file_type": r.file_type,
        "title": FILE_TITLES.get(r.file_type, r.file_type),
        "original_name": r.original_name, "created_at": r.created_at,
    } for r in rows]


@router.post("/{request_id}/tickets")
async def upload_tickets(request_id: int,
                         file_departure: UploadFile = File(..., description="Поле «Отправление»"),
                         file_arrival: UploadFile = File(..., description="Поле «Прибытие»"),
                         db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """Загрузка ровно 2 PDF-билетов. Какой билет «туда», а какой «обратно» —
    система определяет по маршруту внутри билета."""
    req = _get_request(db, request_id)
    _require_hr_stage(req, user)

    for f in (file_departure, file_arrival):
        if not (f.filename or "").lower().endswith(".pdf"):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"«{f.filename}»: нужен файл PDF.")

    folder = _request_dir(req)
    folder.mkdir(parents=True, exist_ok=True)
    tmp_paths: list[Path] = []
    for i, f in enumerate((file_departure, file_arrival)):
        p = folder / f"загрузка_{i + 1}_{_safe_name(f.filename)}"
        p.write_bytes(await f.read())
        tmp_paths.append(p)

    # Определяем «туда»/«обратно» по содержимому (ошибки — понятным языком)
    trip = analyze_pair(str(tmp_paths[0]), str(tmp_paths[1]))
    outbound_idx, inbound_idx = (0, 1) if trip.outbound_is_first else (1, 0)
    files = (file_departure, file_arrival)

    out_path = folder / f"Билет — выезд из Москвы.pdf"
    in_path = folder / f"Билет — возвращение в Москву.pdf"
    tmp_paths[outbound_idx].replace(out_path)
    tmp_paths[inbound_idx].replace(in_path)

    _replace_file_record(db, req, FileRecord.PDF_DEPARTURE, out_path,
                         _safe_name(files[outbound_idx].filename))
    _replace_file_record(db, req, FileRecord.PDF_ARRIVAL, in_path,
                         _safe_name(files[inbound_idx].filename))

    swapped = not trip.outbound_is_first
    log_action(db, "Загрузка PDF-билетов",
               f"Выезд {trip.date_departure:%d.%m.%Y}, возвращение {trip.date_arrival:%d.%m.%Y}, "
               f"город: {trip.destination_city}"
               + (" (файлы в полях были перепутаны — система расставила их по маршруту)" if swapped else ""),
               req.id, user)
    db.commit()

    return {
        "files": _files_out(db, req),
        "parsed": {
            "date_departure": trip.date_departure,
            "date_arrival": trip.date_arrival,
            "days": trip.days,
            "destination_city": trip.destination_city,
            "passenger": trip.passenger,
            "swapped": swapped,
        },
    }


@router.post("/{request_id}/reports")
def generate_excel(request_id: int, data: ReportGenIn,
                   db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Формирование Excel. Требуются оба PDF-билета (жёсткое правило из раздела 5)."""
    req = _get_request(db, request_id)
    _require_hr_stage(req, user)

    pdfs = {r.file_type: r for r in db.scalars(select(FileRecord).where(
        FileRecord.request_id == req.id,
        FileRecord.file_type.in_([FileRecord.PDF_DEPARTURE, FileRecord.PDF_ARRIVAL]))).all()}
    if len(pdfs) != 2:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Сначала загрузите оба PDF-билета («Отправление» и «Прибытие») — "
                            "без них Excel сформировать нельзя.")

    trip = analyze_pair(pdfs[FileRecord.PDF_DEPARTURE].path, pdfs[FileRecord.PDF_ARRIVAL].path)

    # Цель поездки — из заявки (выбрал сотрудник при создании)
    purpose = (req.purpose or "").strip()
    if len(purpose) < 3:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Не указана цель поездки — заполните её в заявке.")

    generated = generate_reports(req, trip, data.trip_type, purpose,
                                 _request_dir(req))
    type_map = {"титул": FileRecord.EXCEL_TITUL}
    # старые Excel убираем перед повторным формированием
    for ftype in EXCEL_TYPES:
        old = db.scalars(select(FileRecord).where(
            FileRecord.request_id == req.id, FileRecord.file_type == ftype)).all()
        for rec in old:
            Path(rec.path).unlink(missing_ok=True)
            db.delete(rec)
    for kind, path in generated:
        db.add(FileRecord(request_id=req.id, file_type=type_map[kind],
                          path=str(path), original_name=path.name))

    req.trip_type = data.trip_type
    req.purpose = purpose
    db.add(req)
    log_action(db, "Сформирован Excel-отчёт «Титул»",
               f"Тип: {data.trip_type} (единый «Титул»). "
               f"Выезд {trip.date_departure:%d.%m.%Y}, возвращение {trip.date_arrival:%d.%m.%Y}, "
               f"суток: {trip.days}, суточные: 700, оплата: {700 * trip.days}",
               req.id, user)

    # Готовый «Титул» автоматически уходит письмом в бухгалтерскую компанию
    # (памятка HR: тема «Командировка МФД/МФО», стандартный текст, файл во вложении)
    titul_path = next((Path(p) for kind, p in generated if kind == "титул"), None)
    if titul_path and titul_path.exists():
        fio = trip.passenger.title() if trip.passenger else req.employee_name
        plan_email(
            db, req.id, settings.TITUL_EMAIL,
            f"Командировка {data.trip_type}",
            f"Коллеги, добрый день!\n"
            f"Направляю информацию о командировке {fio} ({data.trip_type}) "
            f"с {trip.date_departure:%d.%m}–{trip.date_arrival:%d.%m}. "
            f"Просьба принять в работу. Спасибо!",
            attachments=[(titul_path.name, titul_path.read_bytes())],
        )
    db.commit()

    return {
        "files": _files_out(db, req),
        "calculated": {
            "fio": trip.passenger,
            "date_departure": trip.date_departure,
            "date_arrival": trip.date_arrival,
            "days": trip.days,
            "destination_city": trip.destination_city,
            "daily_allowance": 700,
            "payment": 700 * trip.days,
        },
    }


@router.get("/{request_id}/files")
def list_files(request_id: int, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    req = _get_request(db, request_id)
    if not can_view(user, req, viewer_department(db, user), request_department(db, req)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Эта заявка вне вашего доступа")
    if user.role == Role.EMPLOYEE:
        return []  # сотруднику файлы не показываем (билеты он получает письмом)
    return _files_out(db, req)


@router.delete("/{request_id}/files/{file_id}")
def delete_file(request_id: int, file_id: int, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Удаление PDF-билета (например, загруженного по ошибке или автоматически),
    чтобы прикрепить другой вручную. Только билеты и только на этапе HR."""
    req = _get_request(db, request_id)
    _require_hr_stage(req, user)
    rec = db.get(FileRecord, file_id)
    if rec is None or rec.request_id != request_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Файл не найден")
    if rec.file_type not in (FileRecord.PDF_DEPARTURE, FileRecord.PDF_ARRIVAL):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Удалять можно только PDF-билеты; Excel пересоздаются заново.")
    Path(rec.path).unlink(missing_ok=True)
    db.delete(rec)
    log_action(db, "Удалён PDF-билет", FILE_TITLES.get(rec.file_type, rec.file_type), req.id, user)
    db.commit()
    return {"files": _files_out(db, req)}


@router.get("/{request_id}/files/{file_id}/download")
def download_file(request_id: int, file_id: int, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    if user.role == Role.EMPLOYEE:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Файлы доступны только участникам согласования.")
    req = _get_request(db, request_id)
    if not can_view(user, req, viewer_department(db, user), request_department(db, req)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Эта заявка вне вашего доступа")
    rec = db.get(FileRecord, file_id)
    if rec is None or rec.request_id != request_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Файл не найден")
    if not Path(rec.path).exists():
        raise HTTPException(status.HTTP_410_GONE, "Файл отсутствует на диске — сформируйте заново")
    return FileResponse(rec.path, filename=Path(rec.path).name)
