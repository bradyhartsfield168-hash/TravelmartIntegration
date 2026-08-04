"""Заявки: создание (ручной ввод), список, карточка, действия («кнопки»)."""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import Request, Decision, Stage, User, Role, AuditLog, Notification
from app.schemas.schemas import (
    RequestCreateIn, RequestOut, RequestDetailOut, DecisionOut, TimelineStep, ActionIn,
    FactCommentIn, TaxiConnectIn,
)
from app.services.audit import log_action
from app.services.notify import notify_stage, ROLE_EMAILS, ROLE_TITLES
from app.services.workflow import (perform_action, can_act, ALLOWED_ACTIONS, ACTION_TITLES,
                                   STAGE_ROLES)
from app.services.visibility import (
    viewer_department, request_department, can_view, annotate)

router = APIRouter(prefix="/api/requests", tags=["Заявки"])


def _require_view(db: Session, user: User, req: Request) -> None:
    """403, если заявка вне охвата вошедшего (для под-ресурсов заявки)."""
    if not can_view(user, req, viewer_department(db, user), request_department(db, req)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Эта заявка вне вашего доступа")


def _needs_fact_explanation(req: Request) -> bool:
    from app.services.booking_fact import needs_fact_explanation
    return needs_fact_explanation(req)


def _request_out(req: Request) -> dict:
    return {
        "id": req.id, "external_id": req.external_id,
        "employee_name": req.employee_name, "employee_email": req.employee_email,
        "employee_phone": req.employee_phone,
        "destination_city": req.destination_city, "destination_country": req.destination_country,
        "date_start": req.date_start, "date_end": req.date_end,
        "budget": req.budget, "payer": req.payer, "route_info": req.route_info,
        "trip_type": req.trip_type, "purpose": req.purpose,
        "stage": req.stage, "stage_title": Stage.TITLES.get(req.stage, req.stage),
        "status": req.status, "returned_by_director": req.returned_by_director,
        "notify_overrides": req.notify_overrides,
        "employee_id": req.employee_id,
        "dept_head_name": req.dept_head_name, "dept_head_email": req.dept_head_email,
        "trip_composition": req.trip_composition,
        "transport_type": req.transport_type, "transport_class": req.transport_class,
        "transport_cost": req.transport_cost, "accommodation_cost": req.accommodation_cost,
        "over_limit_comment": req.over_limit_comment, "limit_result": req.limit_result,
        "booking_fact": req.booking_fact,
        "fact_over_limit_comment": req.fact_over_limit_comment,
        "needs_fact_explanation": _needs_fact_explanation(req),
        "taxi_wanted": req.taxi_wanted, "taxi_org": req.taxi_org,
        "taxi_status": req.taxi_status,
        "taxi_error": req.taxi_error, "taxi_orders": req.taxi_orders,
        "created_at": req.created_at, "updated_at": req.updated_at,
    }


def _timeline(req: Request) -> list[TimelineStep]:
    """Собирает «ход согласования»: по каждому этапу — что с ним происходит."""
    last_by_stage: dict[str, Decision] = {}
    for d in req.decisions:
        last_by_stage[d.stage] = d  # последнее решение по этапу

    state_by_decision = {
        Decision.APPROVED: "согласовано",
        Decision.REJECTED: "отказано",
        Decision.RETURNED: "возвращено директором",
        Decision.TICKETS_ISSUED: "командировка оформлена",
        Decision.VERIFIED: "проверено, передано в 1С/СБИС",
    }

    steps: list[TimelineStep] = []
    reached_current = False
    for stage in [Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW, Stage.OFFICE_MANAGER,
                  Stage.SBIS_SIGNING]:
        d = last_by_stage.get(stage)
        if req.stage == stage and req.stage not in (Stage.CLOSED, Stage.REJECTED, Stage.SBIS_SIGNING):
            state = "текущий"
            reached_current = True
            # если заявка вернулась от директора — на текущем этапе покажем пометку
            if stage == Stage.DEPT_HEAD_REVIEW and req.returned_by_director:
                state = "текущий (возвращена директором)"
            d = None  # решение по текущему этапу ещё не принято
        elif d is not None and not reached_current:
            state = state_by_decision.get(d.decision, d.decision)
        else:
            state = "ожидается"
            d = None
        steps.append(TimelineStep(
            stage=stage, stage_title=Stage.TITLES[stage], state=state,
            user_name=d.user_name if d else None,
            comment=d.comment if d else None,
            decided_at=d.created_at if d else None,
        ))
    return steps


@router.post("/limit-preview")
def limit_preview(data: RequestCreateIn, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """«Окно сверки лимитов» перед созданием: считает лимиты и показывает,
    кто будет согласовывать (руководитель отдела или сразу директор) — БЕЗ создания заявки."""
    # У человека без рабочей почты в домене портал не сможет ни связать с ним заявку,
    # ни отправить письма — поэтому создание запрещено (решение владельца 2026-07-29).
    from app.services.ad_login import has_real_email
    if not has_real_email(user.email):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "У вашей учётной записи в домене не указана рабочая почта — "
                            "создавать заявки нельзя. Обратитесь в IT, чтобы её добавили.")

    from app.models.models import Employee
    from app.services.employees import find_employee, resolve_dept_head
    from app.services.limits import check_limits, OVERALL_TITLES

    # Сотрудник видит превью только по себе (как и при создании) — не по чужому ФИО.
    preview_name = user.full_name if user.role == Role.EMPLOYEE else data.employee_name
    org = data.payer if data.payer in ("МФД", "МФО") else None
    employee = find_employee(db, preview_name, org)
    category = employee.category if employee else Employee.CAT_STAFF
    result = check_limits(
        db, category=category, destination_city=data.destination_city,
        transport_type=data.transport_type, transport_class=data.transport_class,
        transport_cost=data.transport_cost, accommodation_cost=data.accommodation_cost)
    head = resolve_dept_head(db, employee) if employee else None
    result["overall_title"] = OVERALL_TITLES.get(result["overall"], result["overall"])
    result["employee_found"] = employee is not None
    result["dept_head_name"] = head.full_name if head else None
    result["approver"] = (f"Руководитель отдела: {head.full_name}" if head
                          else "Сразу генеральный директор (руководитель отдела не требуется)")
    return result


@router.post("", response_model=RequestOut)
def create_request(data: RequestCreateIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Ручное создание заявки (режим manual, пока нет API сайта).

    Цепочка ТЗ v4.0: определяем сотрудника из справочника → его руководителя отдела →
    автопроверка лимитов. Если руководителя нет (сам руководитель/директор/не найден) —
    заявка идёт сразу генеральному директору.
    """
    # У человека без рабочей почты в домене портал не сможет ни связать с ним заявку,
    # ни отправить письма — поэтому создание запрещено (решение владельца 2026-07-29).
    from app.services.ad_login import has_real_email
    if not has_real_email(user.email):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "У вашей учётной записи в домене не указана рабочая почта — "
                            "создавать заявки нельзя. Обратитесь в IT, чтобы её добавили.")

    from app.models.models import Employee
    from app.services.employees import (find_employee, resolve_dept_head, find_user_by_name,
                                        normalize_name, resolve_traveler_email)
    from app.services.visibility import viewer_department
    from app.services.limits import check_limits

    if data.date_end < data.date_start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Дата прибытия не может быть раньше даты выбытия")

    # № командировки с сайта должен быть уникален (NULL допускается многократно).
    if data.external_id and db.scalar(
            select(Request).where(Request.external_id == data.external_id)):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Заявка с номером {data.external_id} уже существует")

    # --- Кто командируемый и его почта (модуль 3) ---
    # Организация сотрудника — из плательщика (МФД/МФО), если указан.
    org = data.payer if data.payer in ("МФД", "МФО") else None
    if user.role == Role.EMPLOYEE:
        # сотрудник создаёт только за себя — ФИО и почту берём из его учётки
        traveler_name = user.full_name
        traveler_email = user.email
    else:
        traveler_name = (data.employee_name or "").strip()
        if len(traveler_name) < 3:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Укажите ФИО командируемого сотрудника.")
        if user.role == Role.DEPT_HEAD and normalize_name(traveler_name) != normalize_name(user.full_name):
            emp_chk = find_employee(db, traveler_name, org)
            my_dept = viewer_department(db, user)
            if not (emp_chk and emp_chk.department and my_dept and emp_chk.department == my_dept):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    "Руководитель может создавать заявки только за сотрудников своего отдела.")
        traveler_email = resolve_traveler_email(db, traveler_name)

    employee = find_employee(db, traveler_name, org)
    category = employee.category if employee else Employee.CAT_STAFF

    # --- Автопроверка лимитов ---
    limit_result = check_limits(
        db,
        category=category,
        destination_city=data.destination_city,
        transport_type=data.transport_type,
        transport_class=data.transport_class,
        transport_cost=data.transport_cost,
        accommodation_cost=data.accommodation_cost,
    )
    # При превышении комментарий сотрудника обязателен (ТЗ v4.0).
    over_comment = (data.over_limit_comment or "").strip() or None
    if limit_result.get("overall") == "exceeded" and not over_comment:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Обнаружено превышение лимитов — укажите обязательный комментарий "
                            "(поле «Комментарий к превышению»), чтобы отправить заявку на согласование.")

    # Такси оплачивается с кабинета юр. лица. У GreenEmpire кабинета нет — просьба
    # невыполнима, и сказать об этом надо СРАЗУ, а не после согласования, когда сотрудник
    # уже ждёт машину.
    # ⚠️ Сверяем список юр. лиц, а НЕ наличие ключа: незаполненный ключ — состояние
    # временное («ещё не подключили»), и из-за него нельзя запрещать создание заявки.
    # Про отсутствующий ключ человек узнает при подключении, отдельным понятным текстом.
    if data.taxi_wanted:
        from app.integrations.taxi_yandex import TAXI_ORGS
        if (data.payer or "") not in TAXI_ORGS:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Для юр. лица «{data.payer}» корпоративное такси не подключено."
                if data.payer else
                "Выберите юридическое лицо — без него корпоративное такси не подключить.")

    # --- Руководитель отдела и стартовый этап ---
    head = resolve_dept_head(db, employee) if employee else None
    dept_head_name = head.full_name if head else None
    dept_head_email = None
    if head:
        head_user = find_user_by_name(db, head.full_name)
        dept_head_email = head_user.email if head_user else None

    start_stage = Stage.DEPT_HEAD_REVIEW if head else Stage.DIRECTOR_REVIEW

    # Этапы, которые не нужны: их согласующий сам создал эту заявку (правило —
    # в services/workflow.py, одно место на весь портал).
    from app.services.workflow import stages_to_skip, SKIP_REASONS
    skip = stages_to_skip(user, dept_head_name)
    skip_reason = SKIP_REASONS.get(user.role) if skip else None
    # Директор пропускает и этап руководителя — заявка стартует сразу с его этапа.
    skipped_head_stage = (bool(skip) and start_stage == Stage.DEPT_HEAD_REVIEW
                          and Stage.DIRECTOR_REVIEW in skip)
    if skipped_head_stage:
        start_stage = Stage.DIRECTOR_REVIEW

    req = Request(
        **data.model_dump(exclude={"over_limit_comment", "employee_name", "employee_email"}),
        employee_name=traveler_name, employee_email=traveler_email,
        created_by=user.id, stage=start_stage,
        employee_id=employee.id if employee else None,
        dept_head_name=dept_head_name, dept_head_email=dept_head_email,
        over_limit_comment=over_comment, limit_result=limit_result,
    )
    db.add(req)
    db.flush()

    if skipped_head_stage:
        # Пропущенный этап отмечаем решением, а не пустотой: иначе в «Ходе согласования»
        # будет дыра, и через полгода не понять, кто взял ответственность.
        db.add(Decision(request_id=req.id, stage=Stage.DEPT_HEAD_REVIEW, user_id=user.id,
                        user_name=user.full_name, decision=Decision.APPROVED,
                        comment=skip_reason))

    if skip:
        # Письмо «требуется ваше согласование» не шлём: звать человека, который только
        # что сам создал заявку, незачем. Нужные письма отправит машина состояний ниже.
        pass
    elif head:
        who = f" ({dept_head_name})" if dept_head_name else ""
        notify_stage(db, req, "dept_head",
                     f"Новая заявка №{req.id}: требуется согласование руководителя отдела",
                     f"Сотрудник {req.employee_name} создал заявку на командировку — требуется "
                     f"ваше согласование как руководителя отдела{who}. Проверьте данные заявки.")
    else:
        # Руководитель не определён — сразу директору, с пояснением почему.
        reason = ("сотрудник сам является руководителем отдела или генеральным директором"
                  if employee else "сотрудник не найден в справочнике — отдел не определён")
        notify_stage(db, req, "director",
                     f"Новая заявка №{req.id}: требуется согласование генерального директора",
                     f"Создана заявка на командировку. Этап руководителя отдела пропущен "
                     f"({reason}). Требуется ваше решение.")
    log_action(db, "Создание заявки",
               f"{req.employee_name} → {req.destination_city}; "
               f"лимиты: {limit_result.get('overall')}; "
               f"руководитель: {dept_head_name or 'не определён'}", req.id, user)

    if skip:
        # Выполняем за создателя то же действие, которое он нажал бы руками. Идём через
        # машину состояний — иначе появился бы второй путь провести заявку мимо правил.
        try:
            perform_action(db, req, user, "approve", skip_reason, None)
        except Exception as exc:  # noqa: BLE001 — автоматика не должна терять заявку
            logging.getLogger("portal.requests").exception(
                "Автосогласование заявки %s создателем не выполнено", req.id)
            log_action(db, "Автосогласование не выполнено",
                       f"{type(exc).__name__}: {exc}. Заявку нужно согласовать вручную.",
                       req.id, user)

    db.commit()
    db.refresh(req)
    return _request_out(req)


@router.get("", response_model=list[RequestOut])
def list_requests(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Список заявок в охвате вошедшего (модуль 2): полный охват режется на сервере,
    каждая заявка помечается is_mine/in_my_queue/department для вкладок интерфейса."""
    viewer_dept = viewer_department(db, user)
    out = []
    for r in db.scalars(select(Request).order_by(Request.id.desc())).all():
        req_dept = request_department(db, r)
        if not can_view(user, r, viewer_dept, req_dept):
            continue
        d = _request_out(r)
        d.update(annotate(db, user, r, viewer_dept))
        out.append(d)
    return out


def _request_detail(db: Session, user: User, req: Request) -> dict:
    """Полная карточка заявки (данные + пометки + решения + ход согласования).
    Без проверки охвата — вызывается там, где доступ уже подтверждён."""
    viewer_dept = viewer_department(db, user)
    out = _request_out(req)
    out.update(annotate(db, user, req, viewer_dept))
    out["decisions"] = [DecisionOut(
        id=d.id, stage=d.stage, stage_title=Stage.TITLES.get(d.stage, d.stage),
        user_name=d.user_name, decision=d.decision,
        decision_title=Decision.TITLES.get(d.decision, d.decision),
        comment=d.comment, created_at=d.created_at,
    ) for d in req.decisions]
    out["timeline"] = _timeline(req)
    return out


@router.get("/{request_id}", response_model=RequestDetailOut)
def get_request(request_id: int, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    if not can_view(user, req, viewer_department(db, user), request_department(db, req)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Эта заявка вне вашего доступа")
    return _request_detail(db, user, req)


@router.post("/{request_id}/action", response_model=RequestDetailOut)
def do_action(request_id: int, data: ActionIn, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    """Все «кнопки» этапов проходят через машину состояний — правила обойти нельзя."""
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    perform_action(db, req, user, data.action, data.comment, data.expected_stage)
    db.commit()
    db.refresh(req)
    return _request_detail(db, user, req)


@router.get("/{request_id}/available-actions")
def available_actions(request_id: int, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """Какие кнопки показывать на текущем этапе — только «своей» роли (Фаза 5)."""
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    _require_view(db, user, req)
    required_role = STAGE_ROLES.get(req.stage)
    if required_role and user.role != required_role:
        return {"stage": req.stage, "actions": []}
    # Руководителю чужого отдела кнопок не показываем — то же правило, что на сервере
    # при самом действии (workflow.can_act), чтобы кнопка и результат не расходились.
    if not can_act(db, user, req):
        return {"stage": req.stage, "actions": []}
    actions = sorted(ALLOWED_ACTIONS.get(req.stage, set()))
    return {"stage": req.stage, "actions": [
        {"action": a, "title": ACTION_TITLES[a],
         "comment_required": a in ("reject", "return")} for a in actions
    ]}


@router.put("/{request_id}/notify-emails")
def set_notify_emails(request_id: int, data: dict[str, list[str]],
                      db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Изменить/добавить получателей писем по этапам (ТЗ: «на каждом этапе можно
    поменять почту»). Ключи: dept_head, director, office_manager, hr, accounting,
    employee. Пустой список = вернуть получателя по умолчанию."""
    if user.role == Role.EMPLOYEE:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Менять получателей писем могут только участники согласования.")
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    _require_view(db, user, req)  # нельзя менять получателей чужой (вне охвата) заявки
    allowed_keys = set(ROLE_TITLES)
    cleaned: dict[str, list[str]] = {}
    for key, emails in data.items():
        if key not in allowed_keys:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Неизвестный этап: {key}")
        valid = []
        for e in emails:
            e = e.strip().lower()
            if not e:
                continue
            if "@" not in e or "." not in e.split("@")[-1]:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    f"Похоже, это не почта: «{e}»")
            valid.append(e)
        if valid:
            cleaned[key] = valid
    req.notify_overrides = cleaned or None
    db.add(req)
    log_action(db, "Изменены получатели писем",
               "; ".join(f"{ROLE_TITLES[k]}: {', '.join(v)}" for k, v in cleaned.items())
               or "возвращены получатели по умолчанию", req.id, user)
    db.commit()
    return {"notify_overrides": req.notify_overrides,
            "defaults": {**ROLE_EMAILS, "employee": req.employee_email},
            "titles": ROLE_TITLES}


@router.get("/{request_id}/audit")
def get_audit(request_id: int, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    """Журнал действий по заявке (только для участников согласования)."""
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    _require_view(db, user, req)
    if user.role == Role.EMPLOYEE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Журнал доступен только участникам согласования")
    rows = db.scalars(select(AuditLog).where(AuditLog.request_id == request_id)
                      .order_by(AuditLog.id)).all()
    return [{"id": r.id, "user_name": r.user_name, "action": r.action,
             "details": r.details, "created_at": r.created_at} for r in rows]


@router.get("/{request_id}/notifications")
def get_notifications(request_id: int, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """Журнал писем по заявке (только для участников согласования)."""
    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    _require_view(db, user, req)
    if user.role == Role.EMPLOYEE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Журнал доступен только участникам согласования")
    rows = db.scalars(select(Notification).where(Notification.request_id == request_id)
                      .order_by(Notification.id)).all()
    return [{"id": r.id, "to_email": r.to_email, "subject": r.subject,
             "body": r.body, "send_status": r.send_status, "created_at": r.created_at} for r in rows]


@router.post("/{request_id}/taxi/connect", response_model=RequestDetailOut)
def connect_taxi_endpoint(request_id: int, data: TaxiConnectIn | None = None,
                          db: Session = Depends(get_db),
                          user: User = Depends(get_current_user)):
    """Подключить корпоративное такси вручную — если сотрудник отказался при создании
    заявки, а потом передумал."""
    from datetime import date as _date
    from app.services.employees import normalize_name
    from app.services.taxi_access import connect_taxi

    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")

    # Право: сам командируемый или администратор. Остальным — нет: доступ к корпоративной
    # оплате открывается на конкретного человека, и решать за него не должен никто.
    is_traveler = normalize_name(req.employee_name) == normalize_name(user.full_name)
    if not (is_traveler or user.role == Role.ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Подключить такси может сам командируемый или администратор портала.")
    if req.date_end < _date.today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Командировка уже закончилась — подключать такси не к чему.")

    from app.integrations.taxi_yandex import TAXI_ORGS
    if (req.payer or "") not in TAXI_ORGS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Для юр. лица «{req.payer}» корпоративное такси не подключено."
            if req.payer else
            "В заявке не выбрано юридическое лицо — подключить такси не к чему.")

    if data and data.phone:
        req.employee_phone = data.phone
    req.taxi_wanted = True          # «подключить» и означает «теперь мне такси нужно»
    result = connect_taxi(db, req, user)
    db.commit()
    db.refresh(req)
    if result.get("status") == "ошибка":
        # Заявку не рушим — отдаём карточку, в ней видна причина и кнопка «Повторить».
        logging.getLogger("portal.requests").info(
            "Ручное подключение такси по заявке %s не удалось", req.id)
    return _request_detail(db, user, req)


@router.post("/{request_id}/fact-comment")
def add_fact_comment(request_id: int, data: FactCommentIn, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Пояснение сотрудника, почему фактическая бронь превысила лимиты.
    Пока пояснения нет, заявку нельзя согласовать (проверка в машине состояний)."""
    from app.services.booking_fact import needs_fact_explanation
    from app.services.visibility import is_traveler

    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    # Кто может пояснять: командируемый (своя заявка), его руководитель отдела
    # (в пределах своего отдела) и генеральный директор — на любом этапе.
    # Общий охват (_require_view) здесь не подходит: он не пускает директора к заявке,
    # застрявшей на этапе руководителя отдела, хотя пояснить он вправе.
    if user.role == Role.DIRECTOR or is_traveler(user, req):
        pass
    elif user.role == Role.DEPT_HEAD:
        _require_view(db, user, req)  # руководитель — только свой отдел
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Пояснение по превышению может дать командируемый сотрудник, "
                            "его руководитель или генеральный директор.")
    if not needs_fact_explanation(req):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Пояснение не требуется: превышения лимитов по фактической "
                            "броне нет.")
    comment = (data.comment or "").strip()
    if not comment:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Пояснение не может быть пустым — укажите причину превышения.")

    req.fact_over_limit_comment = comment
    log_action(db, "Пояснение по превышению лимитов (факт)", comment[:300], req.id, user)
    stage_role = "dept_head" if req.stage == Stage.DEPT_HEAD_REVIEW else "director"
    notify_stage(db, req, stage_role,
                 f"Заявка №{req.id}: сотрудник пояснил превышение лимитов",
                 f"{user.full_name} пояснил(а) причину превышения: «{comment}». "
                 "Заявку можно рассматривать.")
    db.commit()
    return {"ok": True, "fact_over_limit_comment": req.fact_over_limit_comment,
            "needs_fact_explanation": False}


@router.post("/{request_id}/provider-link")
def provider_link(request_id: int, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Ссылка перехода к поставщику с предзаполненным маршрутом.

    Права УЖЕ, чем на просмотр: ссылка логинит открывшего у поставщика ПОД ПОЧТОЙ
    командируемого, а заявку видят ещё и HR, администратор, офис-менеджер и руководитель
    отдела — им чужая сессия не положена. Переходит сам командируемый или автор заявки
    (директор оформляет заявки на себя и за других). То же правило в интерфейсе —
    но кнопку можно и обойти, поэтому проверка тут."""
    from app.services.visibility import is_traveler

    req = db.get(Request, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявка не найдена")
    if not (is_traveler(user, req) or req.created_by == user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Переход к поставщику доступен командируемому сотруднику "
                            "и автору заявки.")

    from app.integrations.corteos import build_sso_link
    url = build_sso_link(req)
    if not url:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Переход к поставщику сейчас недоступен. "
                            "Забронируйте на сайте поставщика обычным способом.")
    return {"url": url}
