"""Разбор PDF-билетов (Фаза 2).

Правила из CLAUDE.md (раздел 6.5):
- В комплекте всегда 2 билета: «выезд из Москвы» (туда) и «приезд в Москву» (обратно).
- Какой билет какой — определяем ПО МАРШРУТУ ВНУТРИ билета, а не по имени файла
  (имена бывают перепутаны).
- Дата выбытия = ВЕРХНЯЯ дата (отправление) из билета «выезд из Москвы».
- Дата прибытия = НИЖНЯЯ дата (прибытие) из билета «приезд в Москву».

Как читаем билет (проверено на реальных билетах РЖД/Сапсан):
- слева есть блоки «Отправление по местному времени» и «Прибытие по местному времени»;
- дата и время стоят строкой выше слова-метки, станция — на той же строке правее;
- ФИО пассажира — в правой колонке на уровне блока «Отправление»;
- жирный текст в этих PDF извлекается с удвоенными буквами («ММоосскквваа») — расклеиваем.
"""
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pdfplumber
from fastapi import HTTPException, status

log = logging.getLogger("portal.pdf")

DATE_RE = re.compile(r"^\d{2}\.\d{2}\.\d{4}$")
UPPER_NAME_RE = re.compile(r"^[А-ЯЁ][А-ЯЁ\-]{1,}$")


class TicketParseError(HTTPException):
    def __init__(self, message: str):
        super().__init__(status.HTTP_422_UNPROCESSABLE_ENTITY, message)


@dataclass
class TicketInfo:
    """Что удалось прочитать из одного билета."""
    departure_date: date          # верхняя дата (отправление)
    arrival_date: date            # нижняя дата (прибытие)
    departure_station: str
    arrival_station: str
    passenger: str | None         # ФИО пассажира (как в билете, ЗАГЛАВНЫМИ)

    @property
    def departs_moscow(self) -> bool:
        return "москва" in self.departure_station.lower()

    @property
    def arrives_moscow(self) -> bool:
        return "москва" in self.arrival_station.lower()


@dataclass
class TripDates:
    """Итог разбора пары билетов — то, что идёт в Excel."""
    date_departure: date          # дата выбытия из Москвы
    date_arrival: date            # дата прибытия в Москву
    destination_city: str         # куда ехал сотрудник из Москвы
    passenger: str | None         # ФИО (заглавными, как в билете)
    outbound_is_first: bool       # первый переданный файл = билет «выезд из Москвы»?

    @property
    def days(self) -> int:
        return (self.date_arrival - self.date_departure).days + 1


def _undouble(text: str) -> str:
    """«ММоосскквваа» → «Москва». Если текст не удвоен — возвращаем как есть."""
    return text[::2] if _is_doubled(text) else text


def _is_doubled(text: str) -> bool:
    return len(text) >= 4 and len(text) % 2 == 0 and all(
        text[i] == text[i + 1] for i in range(0, len(text), 2))


def _station_to_city(station: str) -> str:
    """«Санкт-Петербург-Главн.» → «Санкт-Петербург», «Москва Октябрьская» → «Москва»."""
    first = station.split()[0] if station.split() else station
    # отрезаем служебный хвост станции («-Главн.», «-Пасс.» и т.п.)
    return re.sub(r"-(Главн|Пасс|Сорт|Товарн?)\w*\.?$", "", first, flags=re.IGNORECASE).strip(".,")


def parse_ticket(path: str) -> TicketInfo:
    """Читает один PDF-билет: даты, станции, ФИО."""
    try:
        with pdfplumber.open(path) as pdf:
            words = pdf.pages[0].extract_words()
    except Exception as exc:
        log.warning("PDF не открылся (%s): %s", path, exc)
        raise TicketParseError("Не удалось открыть PDF — файл повреждён или это не PDF.")

    dep_marker = next((w for w in words if w["text"].startswith("Отправление")), None)
    arr_marker = next((w for w in words if w["text"].startswith("Прибытие")), None)
    if dep_marker is None or arr_marker is None:
        raise TicketParseError(
            "В PDF не найдены блоки «Отправление»/«Прибытие» — похоже, это не билет. "
            "Проверьте, тот ли файл загружен.")

    def nearest_date(marker_top: float) -> date | None:
        """Дата из левой колонки, ближайшая по вертикали к метке."""
        candidates = [w for w in words if DATE_RE.match(w["text"]) and w["x0"] < 300
                      and abs(w["top"] - marker_top) < 60]
        if not candidates:
            return None
        best = min(candidates, key=lambda w: abs(w["top"] - marker_top))
        return datetime.strptime(best["text"], "%d.%m.%Y").date()

    def station_at(marker_top: float) -> str:
        """Станция — удвоенные жирные слова на строке метки."""
        parts = [
            _undouble(w["text"]) for w in sorted(words, key=lambda w: w["x0"])
            if _is_doubled(w["text"]) and abs(w["top"] - marker_top) < 8
            and 60 < w["x0"] < 310
        ]
        return " ".join(parts).strip()

    dep_date = nearest_date(dep_marker["top"])
    arr_date = nearest_date(arr_marker["top"])
    dep_station = station_at(dep_marker["top"])
    arr_station = station_at(arr_marker["top"])
    if dep_date is None or arr_date is None or not dep_station or not arr_station:
        raise TicketParseError(
            "Не удалось прочитать даты или станции из билета. Возможно, билет другого "
            "формата — передайте файл разработчику, научим систему его понимать.")

    # ФИО пассажира — правая колонка на уровне блока «Отправление»
    name_words = sorted(
        (w for w in words
         if w["x0"] >= 310 and dep_marker["top"] - 6 <= w["top"] <= dep_marker["top"] + 16
         and UPPER_NAME_RE.match(w["text"])),
        key=lambda w: (round(w["top"]), w["x0"]))
    passenger = " ".join(w["text"] for w in name_words) or None

    return TicketInfo(
        departure_date=dep_date, arrival_date=arr_date,
        departure_station=dep_station, arrival_station=arr_station,
        passenger=passenger,
    )


def analyze_pair(path_first: str, path_second: str) -> TripDates:
    """Разбирает пару билетов и определяет, какой из них «туда», а какой «обратно»."""
    first = parse_ticket(path_first)
    second = parse_ticket(path_second)

    outbound = next((t for t in (first, second) if t.departs_moscow), None)   # выезд из Москвы
    inbound = next((t for t in (first, second) if t.arrives_moscow), None)    # приезд в Москву
    if outbound is None or inbound is None or outbound is inbound:
        raise TicketParseError(
            "Не удалось определить билеты «туда» и «обратно»: в паре должен быть один билет "
            "С ОТПРАВЛЕНИЕМ из Москвы и один С ПРИБЫТИЕМ в Москву. Найдено: "
            f"билет 1 — {first.departure_station} → {first.arrival_station}, "
            f"билет 2 — {second.departure_station} → {second.arrival_station}.")

    if inbound.arrival_date < outbound.departure_date:
        raise TicketParseError(
            f"Даты в билетах перепутаны: выезд {outbound.departure_date:%d.%m.%Y} позже "
            f"возвращения {inbound.arrival_date:%d.%m.%Y}. Проверьте файлы.")

    return TripDates(
        date_departure=outbound.departure_date,       # верхняя дата билета «туда»
        date_arrival=inbound.arrival_date,            # нижняя дата билета «обратно»
        destination_city=_station_to_city(outbound.arrival_station),
        passenger=outbound.passenger or inbound.passenger,
        outbound_is_first=(outbound is first),
    )


def attach_ticket_pdfs(db, req, pdfs: list[tuple[str, bytes]]) -> int:
    """Сохраняет присланные PDF в папку заявки и заводит записи файлов.
    Если ровно 2 билета — раскладывает по «отправление/прибытие» правилом маршрута.

    Общая для двух источников: чтение почты и данные от партнёра по API.
    """
    if not pdfs:
        return 0
    from app.models.models import FileRecord
    from app.api.files import _safe_name, _replace_file_record
    from app.services.excel_service import STORAGE_DIR   # тот же источник, что у mail_reader

    dirp = STORAGE_DIR / "requests" / str(req.id)
    dirp.mkdir(parents=True, exist_ok=True)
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
        except Exception as exc:
            log.warning("Не разобрали пару билетов, оставляем в порядке получения: %s", exc)
        _replace_file_record(db, req, FileRecord.PDF_DEPARTURE, dep, dep.name)
        _replace_file_record(db, req, FileRecord.PDF_ARRIVAL, arr, arr.name)
    else:
        # нестандартное число вложений — сохраняем как «отправление», остальное просто в папке
        _replace_file_record(db, req, FileRecord.PDF_DEPARTURE,
                             saved_paths[0], saved_paths[0].name)
    return len(saved_paths)
