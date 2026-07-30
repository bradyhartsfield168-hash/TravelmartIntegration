"""Файлы заявки: финализация оформления офис-менеджером, скачивание.

HR в цепочке больше не участвует (см. CLAUDE.md, «переделка цепочки v4.0» + booking-finalization):
данные оформления вводит офис-менеджер (или приходят по API) — эндпоинт `finalize`
вызывает адаптер `booking_finalize.finalize_from_booking`, который сам собирает
«Титул» и создаёт командировку в 1С.
"""
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import Request, FileRecord, Stage, User, Role
from app.services.audit import log_action
from app.services.excel_service import STORAGE_DIR
from app.services.visibility import can_view, viewer_department, request_department

router = APIRouter(prefix="/api/requests", tags=["Файлы и отчёты"])

FILE_TITLES = {
    FileRecord.PDF_DEPARTURE: "PDF-билет: выезд из Москвы (отправление)",
    FileRecord.PDF_ARRIVAL: "PDF-билет: возвращение в Москву (прибытие)",
    FileRecord.EXCEL_TITUL: "Excel-отчёт «Титул»",
}


def _get_request(db: Session, request_id: int) -> Request:
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    return req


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


@router.post("/{request_id}/finalize")
async def finalize_booking(request_id: int,
                           date_departure: str = Form(...),
                           date_arrival: str = Form(...),
                           destination_city: str = Form(...),
                           passenger: str = Form(""),
                           trip_number: str = Form(""),
                           transport_cost: str = Form(""),
                           tickets: list[UploadFile] = File(default=[]),
                           db: Session = Depends(get_db),
                           user: User = Depends(get_current_user)):
    """Офис-менеджер вводит данные оформления → портал финализирует (Титул+письма+1С+СБИС).
    Временный ручной мостик; при подключении API этот же адаптер заполнится автоматически."""
    from datetime import date as _date
    from app.services.booking_finalize import BookingData, finalize_from_booking
    req = _get_request(db, request_id)
    # Офис-менеджер выведен из процесса (решение владельца 30.07.2026): портал финализирует
    # заявку сам сразу после согласия директора. Этот эндпоинт остался ЗАПАСНЫМ путём на
    # случай, когда автофинализация не удалась (см. _finalize_after_director в workflow.py),
    # поэтому им должны пользоваться директор и администратор — роли «офис-менеджер»
    # домен больше никому не выдаёт, и иначе достроить зависшую заявку было бы некому.
    if user.role not in (Role.DIRECTOR, Role.ADMIN, Role.OFFICE_MANAGER):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Оформление вручную достраивает генеральный директор или администратор.")
    if req.stage != Stage.OFFICE_MANAGER:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Финализация доступна только на этапе оформления "
                            f"(сейчас: «{Stage.TITLES.get(req.stage, req.stage)}»).")
    try:
        booking = BookingData(
            passenger=(passenger.strip() or req.employee_name),
            date_departure=_date.fromisoformat(date_departure),
            date_arrival=_date.fromisoformat(date_arrival),
            destination_city=destination_city.strip() or req.destination_city,
            trip_number=(trip_number.strip() or None),
            transport_cost=float(transport_cost) if transport_cost.strip() else None,
        )
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Проверьте даты и стоимость.")
    pdfs = [(f.filename or "билет.pdf", await f.read()) for f in tickets if f.filename]
    finalize_from_booking(db, req, booking, ticket_pdfs=pdfs, actor=user)
    db.commit()
    return {"ok": True, "stage": req.stage, "files": _files_out(db, req)}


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
    """Удаление PDF-билета (например, загруженного по ошибке при финализации),
    чтобы прикрепить другой вручную. Только билеты и только на этапе оформления —
    файлы теперь приносит офис-менеджер вместе с данными оформления (эндпоинт finalize)."""
    req = _get_request(db, request_id)
    if user.role != Role.OFFICE_MANAGER:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Удалять билеты может только офис-менеджер.")
    if req.stage != Stage.OFFICE_MANAGER:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Удаление билетов доступно на этапе оформления "
            f"(сейчас этап: «{Stage.TITLES.get(req.stage, req.stage)}»).")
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
