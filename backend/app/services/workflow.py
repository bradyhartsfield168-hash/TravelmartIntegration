"""Машина состояний — единственное место, где разрешаются переходы между этапами.

Маршрут (ТЗ «ZVERI», без руководителя отдела командируемого):
    admin_review → director_review → office_manager → hr_processing → closed
    + возврат director_review → admin_review (директор «Не согласовал»)
    + терминальный rejected (админ «Не могу согласовать»)

Жёсткие правила (раздел 5 CLAUDE.md):
    - при любом отказе комментарий ОБЯЗАТЕЛЕН;
    - переходы только по порядку и только через это место;
    - защита от двойных нажатий: если этап уже сменился — действие отклоняется.
"""
from fastapi import HTTPException, status as http_status
from sqlalchemy.orm import Session

from app.models.models import Request, Decision, Stage, User, Role
from app.services.audit import log_action
from app.services.notify import notify_stage


class WorkflowError(HTTPException):
    def __init__(self, message: str, code: int = http_status.HTTP_409_CONFLICT):
        super().__init__(code, message)


# Какие действия разрешены на каком этапе.
# Цепочка ТЗ v4.0: руководитель отдела → (автопроверка лимитов) → директор →
# (авто-оформление) → HR. Офис-менеджер исключён (ТЗ v2.5).
ALLOWED_ACTIONS = {
    Stage.DEPT_HEAD_REVIEW: {"approve", "reject"},
    Stage.DIRECTOR_REVIEW: {"approve", "return"},
    Stage.HR_PROCESSING: {"verified"},
}

# Чья роль принимает решение на каждом этапе (Фаза 5 — права доступа).
# Генеральный директор — полный доступ: может действовать на любом этапе (ТЗ v2.5).
STAGE_ROLES = {
    Stage.DEPT_HEAD_REVIEW: Role.DEPT_HEAD,
    Stage.DIRECTOR_REVIEW: Role.DIRECTOR,
    Stage.HR_PROCESSING: Role.HR,
}

ACTION_TITLES = {
    "approve": "Согласовать",
    "reject": "Не могу согласовать",
    "return": "Не согласовать (возврат руководителю отдела)",
    "verified": "Проверено",
}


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

    # Права доступа (Фаза 5): решение на этапе принимает «своя» роль.
    # Исключение — генеральный директор: у него полный доступ ко всем этапам (ТЗ v2.5).
    required_role = STAGE_ROLES.get(req.stage)
    if required_role and user.role not in (required_role, Role.DIRECTOR):
        raise WorkflowError(
            f"Это действие доступно только роли «{Role.TITLES[required_role]}». "
            f"Вы вошли как «{Role.TITLES.get(user.role, user.role)}».",
            http_status.HTTP_403_FORBIDDEN)

    comment = (comment or "").strip() or None

    # При любом отказе комментарий обязателен
    if action in ("reject", "return") and not comment:
        raise WorkflowError("При отказе комментарий обязателен — укажите причину.",
                            http_status.HTTP_422_UNPROCESSABLE_ENTITY)

    handler = {
        "approve": _approve,
        "reject": _reject,
        "return": _return_to_dept_head,
        "verified": _verified,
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
        # Директор согласовал → оформление билетов АВТОМАТИЧЕСКОЕ (ТЗ v2.5,
        # офис-менеджер исключён из цепочки), заявка сразу уходит в HR.
        # До подключения API заказ на сайте выполняется вручную — офис-менеджеру
        # уходит информационное письмо (временный шаг, уберём при включении API).
        db.add(Decision(
            request_id=req.id, stage=Stage.OFFICE_MANAGER, user_id=None,
            user_name="Система (автоматически)", decision=Decision.TICKETS_ISSUED,
            comment="Оформление запущено автоматически после согласования генерального директора",
        ))
        req.stage = Stage.HR_PROCESSING
        notify_stage(db, req, "employee",
                     f"Командировка №{req.external_id or req.id}: согласована, оформляется",
                     "Командировка согласована генеральным директором и оформляется автоматически. "
                     "Билеты и ваучер на проживание (если бронировался отель) будут отправлены вам "
                     "отдельным письмом.")
        notify_stage(db, req, "office_manager",
                     f"Заявка №{req.id}: оформите билеты на сайте (временный шаг до API)",
                     "Заявка согласована генеральным директором. До подключения автоматической "
                     "интеграции билеты нужно оформить на сайте smart.travelmart.ru вручную. "
                     "Отмечать ничего не требуется — заявка уже передана в HR-отдел.")
        notify_stage(db, req, "hr",
                     f"Заявка №{req.id}: передана в HR-отдел",
                     "Командировка согласована и оформляется. Когда билеты придут, загрузите "
                     "2 PDF-билета и сформируйте Excel-отчёты.")
    log_action(db, "Согласование", f"Этап: {Stage.TITLES[req.stage]}", req.id, user)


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


def _verified(db: Session, req: Request, user: User, comment: str | None):
    """HR: «Проверено» → создание командировки в 1С:ЗУП → «На подписании в СБИС».

    HR проверяет заявку (билеты, «Титул», ход согласования). Требуется сформированный
    «Титул». По нажатию портал создаёт документ «Командировка» в 1С:ЗУП; оттуда она сама
    попадает в СБИС на подписание — это финальная точка процесса в нашем приложении.
    """
    from sqlalchemy import select
    from app.models.models import FileRecord, Employee
    from app.integrations.onec_zup import create_trip_in_1c

    has_excel = db.scalar(select(FileRecord.id).where(
        FileRecord.request_id == req.id,
        FileRecord.file_type.in_([FileRecord.EXCEL_TITUL, FileRecord.EXCEL_UCMS]))) is not None
    if not has_excel:
        raise WorkflowError(
            "Нельзя нажать «Проверено»: сначала загрузите 2 PDF-билета и сформируйте отчёт "
            "«Титул» (блок «Документы» ниже).",
            http_status.HTTP_422_UNPROCESSABLE_ENTITY)

    # Создание командировки в 1С:ЗУП. Пока ONEC_ENABLED=false — заглушка (не роняет процесс).
    employee = db.get(Employee, req.employee_id) if req.employee_id else None
    onec = create_trip_in_1c(req, employee)

    _record(db, req, user, Decision.VERIFIED, comment)
    # системная отметка о результате создания в 1С
    db.add(Decision(
        request_id=req.id, stage=Stage.SBIS_SIGNING, user_id=None,
        user_name="1С:ЗУП (автоматически)", decision=Decision.VERIFIED,
        comment=onec.get("status")))
    req.stage = Stage.SBIS_SIGNING

    extra = [("Сформированный отчёт", f"Титул ({req.trip_type})" if req.trip_type else "Титул"),
             ("Создание в 1С:ЗУП", onec.get("status", "—"))]
    if comment:
        extra.append(("Комментарий HR", comment))
    notify_stage(db, req, "accounting",
                 f"Командировка №{req.external_id or req.id}: проверена и передана в СБИС",
                 "Командировка проверена HR-отделом, создана в 1С:ЗУП и передана в СБИС на подписание. "
                 "Письмо информативное — действий не требуется.", extra)
    log_action(db, "Проверено HR + создание в 1С", onec.get("status", ""), req.id, user)
