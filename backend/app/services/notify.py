"""Сервис уведомлений (Фаза 3).

Письма оформляются по образцу отбивки сайта TravelMart (docs/Пример отбивки.png):
шапка с № командировки и статусом, бюджет, командируемый сотрудник, блок
«Информация о ходе согласования», сводная информация о командировке и
кликабельная кнопка «Открыть заявку» (требование ТЗ).

Получатели: по умолчанию — адреса ролей (ROLE_EMAILS), но для каждой заявки их
можно менять/добавлять (ТЗ: «на каждом этапе можно поменять почту») — переопределения
хранятся в requests.notify_overrides.

Настройки — в backend/.env: EMAIL_ENABLED, SMTP_HOST, SMTP_PORT, SMTP_USER,
SMTP_PASSWORD (пароль приложения Яндекса, НЕ обычный пароль от почты); рассылка,
тестовый получатель и адрес портала переопределяются на экране
«Администрирование → Настройки».
Сбой отправки не ломает согласование: статус ошибки записывается в журнал.
"""
import logging
import smtplib
import ssl
from datetime import datetime
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import Notification, Decision, Stage
from app.services import appsettings

log = logging.getLogger("portal.notify")

# Адреса ролей по умолчанию (раздел 9 CLAUDE.md).
ROLE_EMAILS = {
    "dept_head": "",  # у руководителя отдела нет общего адреса — берём из заявки (dept_head_email)
    "director": "nikolay.bordey@medfarmu.ru",
    "office_manager": "irina.yudina@medfarmu.ru",
    "hr": "hr@medfarmu.ru",
    "accounting": "co.buh@medfarmu.ru",
}

ROLE_TITLES = {
    "dept_head": "Руководитель отдела",
    "director": "Генеральный директор",
    "office_manager": "Офис-менеджер",
    "hr": "HR-отдел",
    "accounting": "Бухгалтерия",
    "employee": "Командируемый сотрудник",
}

SENDER_NAME = "Сервис согласования командировок"

STATUS_COLORS = {  # цвет плашки статуса, как в примере отбивки
    "В процессе": "#1677ff",
    "Завершено": "#52c41a",
    "Согласование невозможно": "#ff4d4f",
}


def link_to_request(db: Session, request_id: int) -> str:
    """Кликабельная ссылка на заявку в нашей программе (для писем).

    Адрес портала берётся через слой настроек: его меняют на экране
    «Администрирование → Настройки», без правки .env и перезапуска.
    """
    return f"{appsettings.get_str(db, 'APP_BASE_URL')}/requests/{request_id}"


def recipients_for(req, role_key: str) -> list[str]:
    """Кому слать на этом шаге: переопределения заявки или адрес роли по умолчанию.
    Для «employee» по умолчанию — почта командируемого из заявки."""
    overrides = (req.notify_overrides or {}).get(role_key) or []
    overrides = [e.strip() for e in overrides if e and e.strip()]
    if overrides:
        return overrides
    if role_key == "employee":
        return [req.employee_email] if req.employee_email else []
    if role_key == "dept_head":
        # У руководителя отдела нет общего адреса — берём тот, что определён в заявке.
        return [req.dept_head_email] if getattr(req, "dept_head_email", None) else []
    default = ROLE_EMAILS.get(role_key)
    return [default] if default else []


# ---------- Оформление письма (по образцу отбивки TravelMart) ----------

def _chain_rows(db: Session, req) -> list[tuple[str, str, str]]:
    """Ход согласования для письма: (этап, кто, состояние)."""
    from sqlalchemy import select
    decisions = db.scalars(select(Decision).where(Decision.request_id == req.id)
                           .order_by(Decision.id)).all()
    last_by_stage = {d.stage: d for d in decisions}
    state_titles = {
        Decision.APPROVED: "согласовано",
        Decision.REJECTED: "отказано",
        Decision.RETURNED: "не согласовано, возвращена",
        Decision.TICKETS_ISSUED: "командировка оформлена",
        Decision.VERIFIED: "проверено, передано в 1С/СБИС",
    }
    rows = []
    for stage in [Stage.DEPT_HEAD_REVIEW, Stage.DIRECTOR_REVIEW, Stage.OFFICE_MANAGER,
                  Stage.SBIS_SIGNING]:
        d = last_by_stage.get(stage)
        if req.stage == stage:
            state, who = "ожидается решение (текущий этап)", "—"
        elif d is not None:
            state = f"{state_titles.get(d.decision, d.decision)} {d.created_at:%d.%m.%Y %H:%M}"
            who = d.user_name or "—"
        else:
            state, who = "ожидается", "—"
        rows.append((Stage.TITLES[stage], who, state))
    return rows


def render_request_email(db: Session, req, intro: str,
                         extra_rows: list[tuple[str, str]] | None = None) -> tuple[str, str]:
    """Собирает текстовую и HTML-версию письма по данным заявки."""
    chain = _chain_rows(db, req)
    url = link_to_request(db, req.id)
    number = f"№{req.external_id}" if req.external_id else f"№{req.id} (внутренний)"

    info_rows = [
        ("Куда", f"{req.destination_country}, {req.destination_city}"),
        ("Даты", f"{req.date_start:%d.%m.%Y} — {req.date_end:%d.%m.%Y}"),
        ("Маршрут и услуги", req.route_info or "—"),
        ("За счёт средств (плательщик)", req.payer or "—"),
    ]
    if req.purpose:
        info_rows.append(("Цель поездки", req.purpose))
    if req.trip_type:
        info_rows.append(("Тип командировки (для отчётов)", req.trip_type))
    info_rows += extra_rows or []

    # --- текстовая версия (хранится в журнале писем) ---
    text_lines = [
        f"Командировка {number} — статус: {req.status}",
        f"Командируемый сотрудник: {req.employee_name}"
        + (f", тел.: {req.employee_phone}" if req.employee_phone else "")
        + (f", email: {req.employee_email}" if req.employee_email else ""),
        f"Бюджет: {req.budget or '—'}",
        "",
        intro,
        "",
        "Ход согласования:",
        *[f"  • {t}: {s}" + (f" — {w}" if w != "—" else "") for t, w, s in chain],
        "",
        "Сводная информация:",
        *[f"  {k}: {v}" for k, v in info_rows],
        "",
        f"Открыть заявку: {url}",
    ]
    text = "\n".join(text_lines)

    # --- HTML-версия (по образцу отбивки) ---
    status_color = STATUS_COLORS.get(req.status, "#1677ff")
    chain_html = "".join(
        f"<tr><td style='padding:8px 12px;font-weight:bold;white-space:nowrap'>{t}</td>"
        f"<td style='padding:8px 12px'>{w}</td>"
        f"<td style='padding:8px 12px'>{s}</td></tr>"
        for t, w, s in chain)
    info_html = "".join(
        f"<tr><td style='padding:7px 12px;border:1px solid #e8e8e8;font-weight:bold;"
        f"white-space:nowrap'>{k}</td>"
        f"<td style='padding:7px 12px;border:1px solid #e8e8e8'>{v}</td></tr>"
        for k, v in info_rows)

    html = f"""
<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#222;
            max-width:680px;margin:0 auto">
  <p style="text-align:center;color:#888;font-size:12px;margin:16px 0">
    Сообщение из сервиса согласования командировок</p>

  <table width="100%" cellpadding="0" cellspacing="0" style="margin-bottom:12px"><tr>
    <td>
      <div style="color:#888;font-size:12px">командировка</div>
      <span style="font-size:20px;font-weight:bold">{number}</span>
      <span style="background:{status_color};color:#fff;font-size:12px;font-weight:bold;
                   padding:3px 10px;border-radius:4px;margin-left:8px;
                   text-transform:uppercase">{req.status}</span>
    </td>
    <td align="right" style="vertical-align:top">
      <div style="color:#888;font-size:12px">бюджет командировки</div>
      <div style="font-size:18px;font-weight:bold">{req.budget or "—"}</div>
    </td>
  </tr></table>

  <div style="margin-bottom:16px">
    <div style="color:#888;font-size:12px">командируемый сотрудник</div>
    <div style="font-size:16px;font-weight:bold">{req.employee_name}</div>
    <div style="color:#555;font-size:13px">
      {("моб. тел.: " + req.employee_phone + "<br>") if req.employee_phone else ""}
      {("email: " + req.employee_email) if req.employee_email else ""}
    </div>
  </div>

  <div style="border:1px solid #d9d9d9;border-radius:6px;padding:14px 16px;
              margin-bottom:16px;background:#fafafa">{intro}</div>

  <div style="border:2px solid #595959;border-radius:4px;margin-bottom:16px">
    <div style="padding:10px 14px;font-weight:bold;font-size:15px;
                border-bottom:1px solid #d9d9d9">Информация о ходе согласования</div>
    <table width="100%" cellpadding="0" cellspacing="0"
           style="background:#fdfcd8;font-size:13px">{chain_html}</table>
  </div>

  <div style="border:2px solid #595959;border-radius:4px;margin-bottom:20px">
    <div style="padding:10px 14px;font-weight:bold;font-size:15px;
                border-bottom:1px solid #d9d9d9">Сводная информация о командировке</div>
    <table width="100%" cellpadding="0" cellspacing="0"
           style="font-size:13px;border-collapse:collapse">{info_html}</table>
  </div>

  <p style="text-align:center;margin:24px 0">
    <a href="{url}" style="background:#1677ff;color:#ffffff;text-decoration:none;
       padding:12px 32px;border-radius:6px;font-weight:bold;display:inline-block;
       font-size:15px">Открыть заявку в программе</a></p>

  <hr style="border:none;border-top:1px solid #eee;margin:20px 0">
  <p style="color:#999;font-size:12px;text-align:center">
    Письмо отправлено автоматически сервисом согласования командировок (mfo.local).</p>
</div>"""
    return text, html


# ---------- Отправка ----------

def _send_now(to_email: str, subject: str, body: str, html: str | None = None,
              attachments: list[tuple[str, bytes]] | None = None) -> str:
    """Отправляет письмо через SMTP. Возвращает статус для журнала.

    Поддерживает два варианта подключения:
    - порт 465 — шифрование сразу (SMTP_SSL), так работает Яндекс;
    - порты 25/587 — обычное подключение + STARTTLS, так работает внутренний
      корпоративный сервер (mail.mfo.local, Exchange).
    Вход по паролю — только если пароль задан: внутренний сервер принимает письма
    от компьютеров локальной сети без пароля (получатели — только свои, @medfarmu.ru).
    """
    # С вложениями письмо собирается как «mixed» (текст + файлы), без — как «alternative»
    if attachments:
        msg = MIMEMultipart("mixed")
        alt = MIMEMultipart("alternative")
        alt.attach(MIMEText(body, "plain", "utf-8"))
        if html:
            alt.attach(MIMEText(html, "html", "utf-8"))
        msg.attach(alt)
        for filename, content in attachments:
            part = MIMEApplication(content)
            part.add_header("Content-Disposition", "attachment", filename=filename)
            msg.attach(part)
    else:
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText(body, "plain", "utf-8"))
        if html:
            msg.attach(MIMEText(html, "html", "utf-8"))
    msg["Subject"] = subject
    msg["From"] = formataddr((SENDER_NAME, settings.SMTP_USER))
    msg["To"] = to_email

    if settings.SMTP_PORT == 465:
        context = ssl.create_default_context()
        server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT,
                                  context=context, timeout=20)
    else:
        server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20)
        try:
            server.starttls()  # шифруем, если сервер умеет
            server.ehlo()
        except smtplib.SMTPException:
            pass  # сервер без STARTTLS — шлём как есть (внутренняя сеть)
    try:
        if settings.SMTP_PASSWORD:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.sendmail(settings.SMTP_USER, [to_email], msg.as_string())
    finally:
        server.quit()
    return f"отправлено {datetime.now():%d.%m.%Y %H:%M}"


def plan_email(db: Session, request_id: int | None, to_email: str, subject: str,
               body: str, html: str | None = None,
               attachments: list[tuple[str, bytes]] | None = None) -> None:
    """Записывает письмо в журнал и, если почта включена, сразу отправляет."""
    if "@" not in (to_email or ""):
        # Получатель без «собаки» — это доменный логин, подставленный вместо почты
        # (у человека в AD нет адреса, см. email_key в ad_login.py). Слать некуда.
        # Записываем в журнал письма заявки, а не только в лог сервера — иначе
        # на вкладке «Письма» не остаётся никакого следа о том, что письмо
        # вообще планировалось.
        log.warning("Письмо «%s» не отправлено: получатель %r — не почта (нет @)", subject, to_email)
        db.add(Notification(
            request_id=request_id, to_email=to_email, subject=subject, body=body,
            send_status="не отправлено: у получателя не указан адрес",
        ))
        return

    # Тестовый режим: все письма перенаправляются на один адрес
    journal_to = to_email
    test_redirect = appsettings.get_str(db, "NOTIFY_TEST_REDIRECT")
    if test_redirect:
        journal_to = f"{test_redirect} (ТЕСТ; настоящий получатель: {to_email})"
        to_email = test_redirect

    if not appsettings.get_bool(db, "EMAIL_ENABLED"):
        status = "запланировано (отправка почты выключена)"
    else:
        try:
            status = _send_now(to_email, subject, body, html, attachments)
        except smtplib.SMTPAuthenticationError:
            status = "ошибка: почта не приняла логин/пароль (нужен пароль приложения Яндекса)"
        except Exception as exc:  # сеть, таймаут и т.п. — фиксируем, но не роняем процесс
            status = f"ошибка отправки: {exc.__class__.__name__}"
            log.warning("Письмо «%s» на %s не отправлено: %s", subject, to_email, exc)

    db.add(Notification(
        request_id=request_id, to_email=journal_to,
        subject=subject, body=body, send_status=status,
    ))


def notify_stage(db: Session, req, role_key: str, subject: str, intro: str,
                 extra_rows: list[tuple[str, str]] | None = None) -> None:
    """Уведомление участнику этапа: красивое письмо по образцу отбивки,
    всем получателям роли (с учётом переопределений заявки)."""
    db.flush()  # чтобы ход согласования включал только что принятое решение
    text, html = render_request_email(db, req, intro, extra_rows)
    for email in recipients_for(req, role_key):
        plan_email(db, req.id, email, subject, text, html)
