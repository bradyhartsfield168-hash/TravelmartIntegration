"""Машина состояний — единственное место, где разрешаются переходы между этапами.

Маршрут (HR убран из цепочки, финализация — отдельным эндпоинтом, 2026-07-24):
    dept_head_review → director_review → office_manager → sbis_signing
    + возврат director_review → dept_head_review (директор «Не согласовал»)
    + терминальный rejected (руководитель отдела «Не могу согласовать»)

Этап office_manager завершается НЕ generic-действием, а эндпоинтом финализации
(вводит данные оформления → адаптер booking_finalize собирает «Титул», письма, 1С
и сам переводит заявку на sbis_signing) — поэтому его нет в ALLOWED_ACTIONS.

Жёсткие правила (раздел 5 CLAUDE.md):
    - при любом отказе комментарий ОБЯЗАТЕЛЕН;
    - переходы только по порядку и только через это место;
    - защита от двойных нажатий: если этап уже сменился — действие отклоняется.
"""
import logging

from fastapi import HTTPException, status as http_status
from sqlalchemy.orm import Session

from app.models.models import Request, Decision, Stage, User, Role
from app.services.audit import log_action
from app.services.booking_fact import needs_fact_explanation
from app.services.notify import notify_stage


class WorkflowError(HTTPException):
    def __init__(self, message: str, code: int = http_status.HTTP_409_CONFLICT):
        super().__init__(code, message)


# Какие действия разрешены на каком этапе.
# Цепочка: руководитель отдела → (автопроверка лимитов) → директор → ОФОРМЛЕНИЕ.
# Этап оформления (office_manager) завершается эндпоинтом финализации, а не
# generic-действием — поэтому у него нет ключа в ALLOWED_ACTIONS.
ALLOWED_ACTIONS = {
    Stage.DEPT_HEAD_REVIEW: {"approve", "reject"},
    Stage.DIRECTOR_REVIEW: {"approve", "return"},
}

# Чья роль принимает решение на каждом этапе (Фаза 5 — права доступа).
# Генеральный директор — полный доступ: может действовать на любом этапе (ТЗ v2.5).
# OFFICE_MANAGER оставлен — используется эндпоинтом финализации для проверки роли.
STAGE_ROLES = {
    Stage.DEPT_HEAD_REVIEW: Role.DEPT_HEAD,
    Stage.DIRECTOR_REVIEW: Role.DIRECTOR,
    Stage.OFFICE_MANAGER: Role.OFFICE_MANAGER,
}

# Пояснение, которое попадает в решение, письмо и журнал при пропуске этапа.
SKIP_REASONS = {
    Role.DIRECTOR: "Этап пропущен — заявку создал генеральный директор.",
    Role.DEPT_HEAD: "Этап пропущен — заявку создал руководитель отдела.",
}


def stages_to_skip(user: User, dept_head_name: str | None) -> list[str]:
    """Какие этапы согласования не нужны, потому что их согласующий сам создал заявку.

    Генеральный директор — последняя инстанция: его заявка не нуждается ни в чьём
    согласии, поэтому пропускаются оба этапа (даже если руководителя у сотрудника нет —
    лишний код на этот случай не нужен, этапа всё равно не будет в цепочке).

    Руководитель отдела пропускает свой этап, только если согласующим для ЭТОГО
    сотрудника портал определил его самого. Проверять одну лишь роль нельзя: в отделе
    бывает несколько руководителей (а с переходом прав на группы домена их станет
    больше), и тогда любой из них обходил бы согласование, просто создав заявку.
    """
    from app.services.employees import normalize_name

    if user.role == Role.DIRECTOR:
        return [Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW]
    if (user.role == Role.DEPT_HEAD and dept_head_name
            and normalize_name(dept_head_name) == normalize_name(user.full_name)):
        return [Stage.DEPT_HEAD_REVIEW]
    return []


ACTION_TITLES = {
    "approve": "Согласовать",
    "reject": "Не могу согласовать",
    "return": "Не согласовать (возврат руководителю отдела)",
}


def can_act(db: Session, user: User, req: Request) -> bool:
    """Может ли вошедший принимать решение по ЭТОЙ заявке сейчас (модуль 5).

    Правило то же, что у вкладки «На согласовании у меня» (visibility.in_queue):
    руководитель отдела действует только на заявках СВОЕГО отдела, директор — на
    своём этапе. Одна функция на кнопки и на сервер — они не разойдутся.
    """
    from app.services.visibility import in_queue, viewer_department, request_department
    return in_queue(user, req, viewer_department(db, user), request_department(db, req))


def perform_action(db: Session, req: Request, user: User, action: str,
                   comment: str | None, expected_stage: str | None) -> Request:
    """Выполняет действие на текущем этапе заявки. Все проверки — здесь."""

    # Защита от двойных нажатий и одновременных действий (раздел 6.3 CLAUDE.md):
    # пользователь видел один этап, а заявка уже на другом → отклоняем с понятным текстом.
    if expected_stage and req.stage != expected_stage:
        raise WorkflowError(
            "Заявка уже перешла на другой этап (возможно, действие выполнил другой сотрудник "
            "или кнопка была нажата дважды). Обновите страницу.")

    allowed = ALLOWED_ACTIONS.get(req.stage, set())
    if action not in allowed:
        raise WorkflowError(
            f"Действие «{ACTION_TITLES.get(action, action)}» недоступно на этапе "
            f"«{Stage.TITLES.get(req.stage, req.stage)}».")

    # Права доступа (Фаза 5): решение на этапе принимает только «своя» роль
    # (директор — на своём этапе director_review).
    required_role = STAGE_ROLES.get(req.stage)
    if required_role and user.role != required_role:
        raise WorkflowError(
            f"Это действие доступно только роли «{Role.TITLES[required_role]}». "
            f"Вы вошли как «{Role.TITLES.get(user.role, user.role)}».",
            http_status.HTTP_403_FORBIDDEN)

    # Роль совпала — но руководитель отдела согласует ТОЛЬКО заявки своего отдела
    # (модуль 5): иначе любой руководитель мог бы решать за чужой отдел.
    if not can_act(db, user, req):
        raise WorkflowError(
            "Эта заявка относится к другому отделу — согласовать её может только "
            "руководитель отдела командируемого сотрудника.",
            http_status.HTTP_403_FORBIDDEN)

    # Превышение лимитов по ФАКТИЧЕСКОЙ броне останавливает движение вперёд: согласовать
    # нельзя, пока сотрудник не пояснит причину. Отказ и возврат при этом разрешены —
    # иначе заявка с молчащим сотрудником зависла бы навсегда.
    if action == "approve" and needs_fact_explanation(req):
        raise WorkflowError(
            "По фактическим данным брони обнаружено превышение лимитов. Заявку нельзя "
            "согласовать, пока командируемый сотрудник не пояснит причину превышения.")

    comment = (comment or "").strip() or None

    # При любом отказе комментарий обязателен
    if action in ("reject", "return") and not comment:
        raise WorkflowError("При отказе комментарий обязателен — укажите причину.",
                            http_status.HTTP_422_UNPROCESSABLE_ENTITY)

    handler = {
        "approve": _approve,
        "reject": _reject,
        "return": _return_to_dept_head,
    }[action]
    handler(db, req, user, comment)

    db.add(req)
    return req


def _record(db: Session, req: Request, user: User, decision: str, comment: str | None):
    db.add(Decision(
        request_id=req.id, stage=req.stage, user_id=user.id,
        user_name=user.full_name, decision=decision, comment=comment,
    ))


def _approve(db: Session, req: Request, user: User, comment: str | None):
    _record(db, req, user, Decision.APPROVED, comment)
    if req.stage == Stage.DEPT_HEAD_REVIEW:
        # Руководитель отдела согласовал → к ген. директору (письмо-отбивка со ссылкой).
        # Итог автопроверки лимитов уже сохранён в req.limit_result (при создании).
        req.stage = Stage.DIRECTOR_REVIEW
        req.returned_by_director = False
        limit_note = _limit_summary_text(req)
        notify_stage(db, req, "director",
                     f"Заявка №{req.id}: требуется согласование генерального директора",
                     "Руководитель отдела согласовал заявку — требуется ваше решение. "
                     + limit_note
                     + (f" Комментарий руководителя отдела: «{comment}»." if comment else ""))
    elif req.stage == Stage.DIRECTOR_REVIEW:
        # Директор согласовал → портал финализирует заявку САМ, без отдельного этапа
        # с человеком: офис-менеджер выведен из процесса (решение владельца 30.07.2026).
        req.stage = Stage.OFFICE_MANAGER
        notify_stage(db, req, "employee",
                     f"Командировка №{req.external_id or req.id}: согласована",
                     "Командировка согласована генеральным директором. Билеты и ваучер на "
                     "проживание (если бронировался отель) придут вам отдельным письмом.")
        _finalize_after_director(db, req, user)
    log_action(db, "Согласование", f"Этап: {Stage.TITLES[req.stage]}", req.id, user)


def _finalize_after_director(db: Session, req: Request, user: User):
    """Финализация сразу после согласия директора, по данным САМОЙ ЗАЯВКИ.

    Офис-менеджера в процессе больше нет, вводить данные оформления некому, поэтому
    «Титул» и документ в 1С строятся из того, что сотрудник указал при создании.
    ⚠️ Это ПЛАНОВЫЕ даты и город: если поездка фактически состоялась в другие даты,
    расхождение никто не поправит. Когда подключат чтение почты или API TravelMart,
    фактические данные придут через тот же адаптер (booking_finalize) и заменят план.

    Сбой финализации (нет сотрудника в справочнике 1С, недоступна 1С, не собрался
    «Титул») НЕ отменяет согласование директора: заявка остаётся на этапе оформления,
    и её можно достроить вручную эндпоинтом финализации. Директор получает письмо —
    иначе заявка молча зависла бы.
    """
    from app.services.booking_finalize import BookingData, finalize_from_booking
    try:
        finalize_from_booking(db, req, BookingData(
            passenger=req.employee_name,
            date_departure=req.date_start,
            date_arrival=req.date_end,
            destination_city=req.destination_city,
            trip_number=req.external_id,
            transport_cost=req.transport_cost,
        ), actor=user)
    except Exception as exc:  # noqa: BLE001 — согласование важнее финализации
        # ponytail: часть писем/файлов могла успеть записаться до сбоя — при ручном
        # повторе возможен дубль письма. Разделять на транзакции, если это всплывёт.
        logging.getLogger("portal.workflow").exception(
            "Автофинализация заявки %s после согласования директора не удалась", req.id)
        notify_stage(db, req, "director",
                     f"Заявка №{req.id}: согласована, но не оформлена автоматически",
                     "Заявка согласована, но портал не смог автоматически сформировать «Титул» "
                     f"и создать командировку в 1С. Причина: {exc}. Заявка ждёт оформления "
                     "вручную в карточке.")
        log_action(db, "Автофинализация не удалась", str(exc), req.id, user)


def _limit_summary_text(req: Request) -> str:
    """Короткая фраза об итоге автопроверки лимитов для писем."""
    from app.services.limits import OVERALL_TITLES
    res = req.limit_result or {}
    overall = res.get("overall")
    if not overall:
        return ""
    return f"Автопроверка лимитов: {OVERALL_TITLES.get(overall, overall)}."


def _reject(db: Session, req: Request, user: User, comment: str):
    """Руководитель отдела: «Не могу согласовать» → терминальный отказ + письмо сотруднику."""
    _record(db, req, user, Decision.REJECTED, comment)
    req.stage = Stage.REJECTED
    notify_stage(db, req, "employee",
                 f"Командировка №{req.external_id or req.id}: согласование невозможно",
                 f"К сожалению, согласовать командировку не получилось. Причина: «{comment}».")
    log_action(db, "Отказ в согласовании", f"Причина: {comment}", req.id, user)


def _return_to_dept_head(db: Session, req: Request, user: User, comment: str):
    """Ген. директор: «Не согласовать» → возврат руководителю отдела (НЕ завершает заявку).
    Оповещение об отказе с причиной: руководитель отдела + сотрудник (ТЗ v4.0)."""
    _record(db, req, user, Decision.RETURNED, comment)
    req.stage = Stage.DEPT_HEAD_REVIEW
    req.returned_by_director = True
    notify_stage(db, req, "dept_head",
                 f"Заявка №{req.id}: возвращена генеральным директором",
                 f"Генеральный директор не согласовал заявку и вернул её на доработку. "
                 f"Комментарий: «{comment}».")
    notify_stage(db, req, "employee",
                 f"Командировка №{req.external_id or req.id}: отказ генерального директора",
                 f"Генеральный директор не согласовал командировку. Комментарий: «{comment}». "
                 "Заявка возвращена руководителю отдела на доработку.")
    log_action(db, "Возврат директором", f"Причина: {comment}", req.id, user)
