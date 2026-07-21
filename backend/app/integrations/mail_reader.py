"""Авточтение почты (Путь 1) — № командировки и PDF-билеты из писем TravelMart.

Идея: сотрудник бронирует на сайте TravelMart, а нам на ящик hr@ приходит письмо-отбивка
(с номером командировки и данными) и письма с PDF-билетами. Этот модуль сам читает ящик
по IMAP, достаёт номер + вложенные PDF и подставляет их в заявку — вручную вводить ничего
не нужно. Тот же механизм закрывает и «авто-номер», и «авто-билеты» (см. CLAUDE.md).

Пока `MAIL_IMAP_ENABLED=false` — чтение не запускается (нужен доступ к ящику от IT:
включённый IMAP на Exchange + пароль). Настройки — в config.py / .env (MAIL_IMAP_*).

⚠️ Разбор текста письма-отбивки (номер/даты) сделан по образцу из docs/Пример отбивки.png,
но регулярные выражения нужно СВЕРИТЬ на реальном письме (помечено TODO). Скачивание и
прикрепление PDF-билетов работает независимо от разбора текста.
"""
from __future__ import annotations

import email
import imaplib
import re
from dataclasses import dataclass, field
from datetime import date
from email.header import decode_header, make_header
from email.message import Message
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import Request, FileRecord, Stage
from app.services.excel_service import STORAGE_DIR


# ----------------------------- Модель разобранного письма -----------------------------

@dataclass
class ParsedMail:
    uid: str
    from_addr: str
    subject: str
    trip_number: str | None = None          # № командировки с сайта (external_id)
    budget: str | None = None               # бюджет командировки, напр. «10 149 ₽»
    date_start: date | None = None
    date_end: date | None = None
    employee_email: str | None = None
    pdfs: list[tuple[str, bytes]] = field(default_factory=list)  # [(имя_файла, содержимое)]
    body_text: str = ""


# ----------------------------- Подключение к IMAP -----------------------------

def _connect() -> imaplib.IMAP4:
    """Открывает соединение с почтовым сервером по настройкам из .env."""
    if settings.MAIL_IMAP_SSL:
        conn = imaplib.IMAP4_SSL(settings.MAIL_IMAP_HOST, settings.MAIL_IMAP_PORT)
    else:
        conn = imaplib.IMAP4(settings.MAIL_IMAP_HOST, settings.MAIL_IMAP_PORT)
        conn.starttls()
    conn.login(settings.MAIL_IMAP_USER, settings.MAIL_IMAP_PASSWORD)
    return conn


def test_connection() -> dict:
    """Проверка доступа к ящику (для запуска после получения пароля от IT).
    Возвращает {ok, status} — сколько всего и непрочитанных писем в папке."""
    if not settings.MAIL_IMAP_ENABLED:
        return {"ok": False, "status": "Авточтение почты выключено (MAIL_IMAP_ENABLED=false)."}
    try:
        conn = _connect()
        conn.select(settings.MAIL_IMAP_FOLDER)
        total = conn.search(None, "ALL")[1][0].split()
        unseen = conn.search(None, "UNSEEN")[1][0].split()
        conn.logout()
        return {"ok": True, "status": f"Подключение к {settings.MAIL_IMAP_USER} успешно: "
                f"всего писем {len(total)}, непрочитанных {len(unseen)}."}
    except Exception as exc:
        return {"ok": False, "status": f"Нет доступа к ящику: {exc.__class__.__name__}: {exc}"}


# ----------------------------- Разбор письма -----------------------------

def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def _sender_matches(from_addr: str) -> bool:
    """Письмо от TravelMart/подрядчика? (список отправителей в настройке; пусто = любой)."""
    senders = [s.strip().lower() for s in settings.MAIL_TRAVELMART_SENDERS.split(",") if s.strip()]
    if not senders:
        return True
    low = from_addr.lower()
    return any(s in low for s in senders)


# Регулярки разбора отбивки. TODO: сверить на реальном письме TravelMart.
_RE_TRIP_NUMBER = re.compile(r"(?:командировк\w*|поездк\w*)\D{0,20}?(\d{6,8})", re.IGNORECASE)
_RE_TRIP_NUMBER_FALLBACK = re.compile(r"№\s*(\d{6,8})")
_RE_BUDGET = re.compile(r"([\d\s]{3,})\s*(?:₽|руб)", re.IGNORECASE)
_RE_DATE = re.compile(r"(\d{2})[.\-/](\d{2})[.\-/](\d{4})")
_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _parse_body(text: str) -> dict:
    """Достаёт из текста письма номер командировки, бюджет, даты (best-effort)."""
    out: dict = {}
    m = _RE_TRIP_NUMBER.search(text) or _RE_TRIP_NUMBER_FALLBACK.search(text)
    if m:
        out["trip_number"] = m.group(1)
    m = _RE_BUDGET.search(text)
    if m:
        out["budget"] = re.sub(r"\s+", " ", m.group(1)).strip() + " ₽"
    dates = []
    for d, mth, y in _RE_DATE.findall(text):
        try:
            dates.append(date(int(y), int(mth), int(d)))
        except ValueError:
            pass
    if dates:
        out["date_start"] = min(dates)
        out["date_end"] = max(dates)
    return out


def _extract_text_and_pdfs(msg: Message) -> tuple[str, list[tuple[str, bytes]]]:
    """Собирает текст письма и все PDF-вложения."""
    text_parts: list[str] = []
    pdfs: list[tuple[str, bytes]] = []
    for part in msg.walk():
        ctype = part.get_content_type()
        disp = str(part.get("Content-Disposition") or "")
        filename = _decode(part.get_filename())
        if ctype == "application/pdf" or (filename or "").lower().endswith(".pdf"):
            payload = part.get_payload(decode=True)
            if payload:
                pdfs.append((filename or f"билет_{len(pdfs)+1}.pdf", payload))
        elif ctype == "text/plain" and "attachment" not in disp:
            payload = part.get_payload(decode=True)
            if payload:
                charset = part.get_content_charset() or "utf-8"
                text_parts.append(payload.decode(charset, "replace"))
        elif ctype == "text/html" and "attachment" not in disp and not text_parts:
            payload = part.get_payload(decode=True)
            if payload:
                charset = part.get_content_charset() or "utf-8"
                html = payload.decode(charset, "replace")
                text_parts.append(re.sub(r"<[^>]+>", " ", html))  # грубо снимаем теги
    return "\n".join(text_parts), pdfs


def fetch_travelmart_messages(mark_seen: bool = False, limit: int = 50) -> list[ParsedMail]:
    """Читает НЕпрочитанные письма от TravelMart/подрядчиков, разбирает их.
    mark_seen=False — письма остаются непрочитанными (для безопасной отладки)."""
    if not settings.MAIL_IMAP_ENABLED:
        return []
    conn = _connect()
    result: list[ParsedMail] = []
    try:
        conn.select(settings.MAIL_IMAP_FOLDER)
        uids = conn.search(None, "UNSEEN")[1][0].split()
        for uid in uids[-limit:]:
            fetch_flag = "(RFC822)" if mark_seen else "(BODY.PEEK[])"
            raw = conn.fetch(uid, fetch_flag)[1][0][1]
            msg = email.message_from_bytes(raw)
            from_addr = _decode(msg.get("From"))
            if not _sender_matches(from_addr):
                continue
            subject = _decode(msg.get("Subject"))
            body, pdfs = _extract_text_and_pdfs(msg)
            parsed = ParsedMail(uid=uid.decode(), from_addr=from_addr, subject=subject,
                                pdfs=pdfs, body_text=body)
            data = _parse_body(subject + "\n" + body)
            parsed.trip_number = data.get("trip_number")
            parsed.budget = data.get("budget")
            parsed.date_start = data.get("date_start")
            parsed.date_end = data.get("date_end")
            em = _RE_EMAIL.search(body)
            parsed.employee_email = em.group(0) if em else None
            result.append(parsed)
    finally:
        conn.logout()
    return result


# ----------------------------- Подстановка в заявку -----------------------------

def _request_dir(request_id: int) -> Path:
    d = STORAGE_DIR / "requests" / str(request_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _match_request(db: Session, mail: ParsedMail) -> Request | None:
    """Ищет заявку, к которой относится письмо: сначала по № командировки (external_id),
    затем — как запас — по почте сотрудника среди незавершённых заявок."""
    if mail.trip_number:
        req = db.scalar(select(Request).where(Request.external_id == mail.trip_number))
        if req:
            return req
    if mail.employee_email:
        reqs = db.scalars(select(Request).where(
            Request.employee_email == mail.employee_email,
            Request.stage.notin_([Stage.CLOSED, Stage.REJECTED, Stage.SBIS_SIGNING]))
            .order_by(Request.id.desc())).all()
        if len(reqs) == 1:
            return reqs[0]
    return None


def _attach_pdfs(db: Session, req: Request, pdfs: list[tuple[str, bytes]]) -> int:
    """Сохраняет присланные PDF в папку заявки и заводит записи файлов.
    Если ровно 2 билета — раскладывает по «отправление/прибытие» правилом маршрута."""
    if not pdfs:
        return 0
    from app.services.pdf_service import analyze_pair, parse_ticket  # локальный импорт
    from app.api.files import _safe_name, _replace_file_record

    dirp = _request_dir(req.id)
    saved_paths: list[Path] = []
    for name, content in pdfs:
        path = dirp / _safe_name(name)
        path.write_bytes(content)
        saved_paths.append(path)

    if len(saved_paths) == 2:
        dep, arr = saved_paths[0], saved_paths[1]
        try:
            # то же правило, что при ручной загрузке: какой билет «туда», какой «обратно»
            pair = analyze_pair(str(saved_paths[0]), str(saved_paths[1]))
            if not pair.outbound_is_first:
                dep, arr = saved_paths[1], saved_paths[0]
        except Exception:
            pass  # не разобрали пару — оставляем в порядке получения
        _replace_file_record(db, req, FileRecord.PDF_DEPARTURE, dep, dep.name)
        _replace_file_record(db, req, FileRecord.PDF_ARRIVAL, arr, arr.name)
    else:
        # нестандартное число вложений — сохраняем как «отправление», остальное просто в папке
        _replace_file_record(db, req, FileRecord.PDF_DEPARTURE,
                             saved_paths[0], saved_paths[0].name)
    return len(saved_paths)


def poll_and_attach(db: Session, mark_seen: bool = True) -> dict:
    """Основная фоновая операция: прочитать ящик и подставить номер+билеты в заявки.
    Возвращает сводку {matched, unmatched, attached_pdfs} для журнала."""
    if not settings.MAIL_IMAP_ENABLED:
        return {"ok": False, "status": "Авточтение почты выключено (MAIL_IMAP_ENABLED=false)."}

    mails = fetch_travelmart_messages(mark_seen=False)  # сначала читаем без пометки
    matched = 0
    unmatched: list[str] = []
    attached = 0
    processed_uids: list[str] = []

    for mail in mails:
        req = _match_request(db, mail)
        if req is None:
            unmatched.append(mail.trip_number or mail.subject[:40])
            continue
        if mail.trip_number and not req.external_id:
            req.external_id = mail.trip_number
        if mail.budget and not req.budget:
            req.budget = mail.budget
        attached += _attach_pdfs(db, req, mail.pdfs)
        db.add(req)
        matched += 1
        processed_uids.append(mail.uid)

    db.commit()

    # помечаем прочитанными только реально обработанные письма
    if mark_seen and processed_uids:
        try:
            conn = _connect()
            conn.select(settings.MAIL_IMAP_FOLDER)
            for uid in processed_uids:
                conn.store(uid.encode(), "+FLAGS", "\\Seen")
            conn.logout()
        except Exception:
            pass

    return {"ok": True, "matched": matched, "attached_pdfs": attached,
            "unmatched": unmatched,
            "status": f"Обработано писем: сопоставлено {matched}, PDF прикреплено {attached}, "
                      f"не сопоставлено {len(unmatched)}."}


# ----------------------------- Ручной запуск для проверки -----------------------------

if __name__ == "__main__":  # python -m app.integrations.mail_reader
    import sys, io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    print("Проверка подключения к ящику…")
    print(" ", test_connection()["status"])
    if settings.MAIL_IMAP_ENABLED:
        print("\nЧитаю непрочитанные письма от TravelMart (без пометки прочитанными):")
        for m in fetch_travelmart_messages(mark_seen=False):
            print(f"  • от {m.from_addr[:40]:40s} | тема: {m.subject[:50]}")
            print(f"    № командировки: {m.trip_number} | бюджет: {m.budget} | "
                  f"даты: {m.date_start}–{m.date_end} | PDF: {len(m.pdfs)}")
