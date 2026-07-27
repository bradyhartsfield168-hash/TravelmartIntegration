# Чистка мёртвого кода: план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Шаги — чекбоксы.

**Goal:** Удалить из кода остатки прошлых версий маршрута, чтобы их нельзя было принять за рабочие.

**Architecture:** Чистое удаление, без переименований и улучшений живого кода. Две задачи: серверная часть (роль, два этапа, мёртвые подписи, поле) и интерфейс (недостижимые ветки подбора картинок). Поведение портала для пользователя не меняется ни в чём.

**Tech Stack:** Python 3.12 + FastAPI + SQLAlchemy (SQLite), React + TypeScript.

**Spec:** `docs/superpowers/specs/2026-07-27-dead-code-cleanup-design.md`

## Global Constraints

- Python — ТОЛЬКО `C:\TravelmartIntegration\backend\.venv\Scripts\python.exe`. Системный не использовать.
- Запуск тестов (PowerShell): `Set-Location C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'; & 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' <файл>`
- Тесты проекта — отдельные скрипты со счётчиком OK/FAIL, НЕ pytest. Новых тестов эта работа не добавляет.
- Комментарии и тексты — на русском.
- Ветка `feature/dead-code-cleanup`, коммит после каждой задачи.
- Новых зависимостей не добавлять.
- Принцип ponytail: только удаление; ничего не переписывать «заодно».
- **Оставить намеренно:** `Stage.CLOSED` (участвует в живых проверках терминального состояния), `Role.HR` (HR получает уведомления и видит заявки), константу `Decision.CLOSED` (может встретиться в старых записях журнала), физическую колонку `raw_data` в базе, комментарии про UCMS в `excel_service.py`.
- **Строку пользователя Кабановой в базе НЕ удалять** — только перестать её заводить в коде.
- На порту 8000 может работать портал владельца: не останавливать его и не занимать этот порт.

## File Structure

| Файл | Что меняется |
|---|---|
| `backend/app/models/models.py` | убрать `Role.ADMIN_HEAD` (константа, `ALL`, `TITLES`), `Stage.ADMIN_REVIEW`, `Stage.HR_PROCESSING` (константы и обе подписи), поле `Request.raw_data` |
| `backend/app/services/seed.py` | убрать строку заведения Кабановой |
| `backend/app/services/notify.py` | убрать ключ `"admin_head"` из `ROLE_EMAILS` и `ROLE_TITLES`, подпись `Decision.CLOSED` |
| `backend/app/api/requests.py` | убрать подпись `Decision.CLOSED`, упоминание `admin_head` в описании эндпоинта |
| `backend/app/main.py` | убрать две строки переноса старых заявок |
| `frontend/src/scenes.tsx` | убрать недостижимые ветки `case 'admin_review'` и `case 'hr_processing'` |

---

## Task 1: Серверная часть

**Files:**
- Modify: `backend/app/models/models.py`, `backend/app/services/seed.py`, `backend/app/services/notify.py`, `backend/app/api/requests.py`, `backend/app/main.py`
- Temp (не коммитить): `backend/_check_overrides.py`

**Interfaces:**
- Consumes: ничего от других задач.
- Produces: имена `Role.ADMIN_HEAD`, `Stage.ADMIN_REVIEW`, `Stage.HR_PROCESSING`, `Request.raw_data` перестают существовать. Задача 2 (интерфейс) от этого не зависит — там свои строковые литералы.

- [ ] **Step 1: Роль административного отдела — `backend/app/models/models.py`**

Было:

```python
    DEPT_HEAD = "dept_head"            # Руководитель отдела командируемого сотрудника (ТЗ v4.0)
    ADMIN_HEAD = "admin_head"          # Руководитель админ. отдела (устар.: выведен из цепочки)
    DIRECTOR = "director"              # Генеральный директор
    OFFICE_MANAGER = "office_manager"  # Офис-менеджер
    HR = "hr"                          # HR-отдел
    EMPLOYEE = "employee"              # Обычный сотрудник

    ALL = [DEPT_HEAD, ADMIN_HEAD, DIRECTOR, OFFICE_MANAGER, HR, EMPLOYEE]

    TITLES = {
        DEPT_HEAD: "Руководитель отдела",
        ADMIN_HEAD: "Руководитель административного отдела",
        DIRECTOR: "Генеральный директор",
```

Стало:

```python
    DEPT_HEAD = "dept_head"            # Руководитель отдела командируемого сотрудника (ТЗ v4.0)
    DIRECTOR = "director"              # Генеральный директор
    OFFICE_MANAGER = "office_manager"  # Офис-менеджер
    HR = "hr"                          # HR-отдел (в цепочке не участвует, но получает уведомления)
    EMPLOYEE = "employee"              # Обычный сотрудник

    ALL = [DEPT_HEAD, DIRECTOR, OFFICE_MANAGER, HR, EMPLOYEE]

    TITLES = {
        DEPT_HEAD: "Руководитель отдела",
        DIRECTOR: "Генеральный директор",
```

- [ ] **Step 2: Два мёртвых этапа — `backend/app/models/models.py`**

Было:

```python
    DEPT_HEAD_REVIEW = "dept_head_review"  # 1. Согласование руководителем отдела сотрудника (ТЗ v4.0)
    ADMIN_REVIEW = "admin_review"          # устар.: этап админ. отдела (оставлен для миграции старых заявок)
    DIRECTOR_REVIEW = "director_review"    # 2. Согласование ген. директором
    OFFICE_MANAGER = "office_manager"      # 3. Оформление билетов в TravelMart (офис-менеджер, схема-«мостик»)
    HR_PROCESSING = "hr_processing"        # 4. Обработка HR
    SBIS_SIGNING = "sbis_signing"          # 5. Создана в 1С → на подписании в СБИС (финальная точка приложения)
```

Стало (нумерацию этапов в комментариях приводим в порядок — она сдвинулась):

```python
    DEPT_HEAD_REVIEW = "dept_head_review"  # 1. Согласование руководителем отдела сотрудника (ТЗ v4.0)
    DIRECTOR_REVIEW = "director_review"    # 2. Согласование ген. директором
    OFFICE_MANAGER = "office_manager"      # 3. Оформление билетов (сейчас вручную офис-менеджером,
                                           #    позже — автоматически через API сервиса билетов)
    SBIS_SIGNING = "sbis_signing"          # 4. Создана в 1С → на подписании в СБИС (финальная точка)
```

Было:

```python
    TITLES = {
        DEPT_HEAD_REVIEW: "Согласование руководителем отдела",
        ADMIN_REVIEW: "Проверка административным отделом",
        DIRECTOR_REVIEW: "Согласование генеральным директором",
        # Офис-менеджер оформляет билеты на TravelMart и вводит данные оформления в портал →
        # финализация (Титул + 1С + СБИС). При подключении API данные придут автоматически.
        OFFICE_MANAGER: "Оформление билетов (офис-менеджер)",
        HR_PROCESSING: "Обработка HR-отделом",  # устар.: этап убран из цепочки, константа для миграции
        SBIS_SIGNING: "На подписании в СБИС",
```

Стало:

```python
    TITLES = {
        DEPT_HEAD_REVIEW: "Согласование руководителем отдела",
        DIRECTOR_REVIEW: "Согласование генеральным директором",
        # Офис-менеджер оформляет билеты на TravelMart и вводит данные оформления в портал →
        # финализация (Титул + 1С + СБИС). При подключении API данные придут автоматически.
        OFFICE_MANAGER: "Оформление билетов (офис-менеджер)",
        SBIS_SIGNING: "На подписании в СБИС",
```

Строку `CLOSED = "closed"` и её подпись `CLOSED: "Закрыто"` НЕ трогать.

- [ ] **Step 3: Поле `raw_data` — `backend/app/models/models.py`**

Было:

```python
    route_info: Mapped[str | None] = mapped_column(Text)                     # Описание маршрута/услуг
    raw_data: Mapped[dict | None] = mapped_column(JSON)                      # Сырой снимок данных с сайта
```

Стало:

```python
    route_info: Mapped[str | None] = mapped_column(Text)                     # Описание маршрута/услуг
```

Если после удаления импорт `JSON` в файле больше нигде не используется — убрать и его; если используется (поле `limit_result`, `notify_overrides`) — оставить. **Проверить поиском, а не предположить.**

- [ ] **Step 4: Учётка Кабановой — `backend/app/services/seed.py`**

Было:

```python
STAFF = [
    ("Руководитель отдела (тест)", "dept.head@medfarmu.ru", Role.DEPT_HEAD),
    ("Кабанова Валентина", "valentina.kabanova@medfarmu.ru", Role.ADMIN_HEAD),
    ("Бордей Николай", "nikolay.bordey@medfarmu.ru", Role.DIRECTOR),
```

Стало:

```python
STAFF = [
    ("Руководитель отдела (тест)", "dept.head@medfarmu.ru", Role.DEPT_HEAD),
    ("Бордей Николай", "nikolay.bordey@medfarmu.ru", Role.DIRECTOR),
```

- [ ] **Step 5: Адреса и подписи писем — `backend/app/services/notify.py`**

Было:

```python
ROLE_EMAILS = {
    "dept_head": "",  # у руководителя отдела нет общего адреса — берём из заявки (dept_head_email)
    "admin_head": "valentina.kabanova@medfarmu.ru",
    "director": "nikolay.bordey@medfarmu.ru",
```

Стало:

```python
ROLE_EMAILS = {
    "dept_head": "",  # у руководителя отдела нет общего адреса — берём из заявки (dept_head_email)
    "director": "nikolay.bordey@medfarmu.ru",
```

Было:

```python
ROLE_TITLES = {
    "dept_head": "Руководитель отдела",
    "admin_head": "Административный отдел",
    "director": "Генеральный директор",
```

Стало:

```python
ROLE_TITLES = {
    "dept_head": "Руководитель отдела",
    "director": "Генеральный директор",
```

Было:

```python
        Decision.TICKETS_ISSUED: "командировка оформлена",
        Decision.CLOSED: "закрыто",
        Decision.VERIFIED: "проверено, передано в 1С/СБИС",
```

Стало:

```python
        Decision.TICKETS_ISSUED: "командировка оформлена",
        Decision.VERIFIED: "проверено, передано в 1С/СБИС",
```

- [ ] **Step 6: Подпись и описание — `backend/app/api/requests.py`**

Было:

```python
        Decision.TICKETS_ISSUED: "командировка оформлена",
        Decision.CLOSED: "закрыто",
        Decision.VERIFIED: "проверено, передано в 1С/СБИС",
```

Стало:

```python
        Decision.TICKETS_ISSUED: "командировка оформлена",
        Decision.VERIFIED: "проверено, передано в 1С/СБИС",
```

Было:

```python
    """Изменить/добавить получателей писем по этапам (ТЗ: «на каждом этапе можно
    поменять почту»). Ключи: admin_head, director, office_manager, hr, accounting,
    employee. Пустой список = вернуть получателя по умолчанию."""
```

Стало:

```python
    """Изменить/добавить получателей писем по этапам (ТЗ: «на каждом этапе можно
    поменять почту»). Ключи: dept_head, director, office_manager, hr, accounting,
    employee. Пустой список = вернуть получателя по умолчанию."""
```

- [ ] **Step 7: Перенос старых заявок — `backend/app/main.py`**

Было:

```python
    # Старые заявки с этапа админ. отдела переводим на руководителя отдела.
    _safe_exec(_conn, "UPDATE requests SET stage='dept_head_review' WHERE stage='admin_review'")
    # HR убран из цепочки (2026-07-24): зависшие на этапе HR заявки — назад на оформление
    # (там их надо провести через эндпоинт финализации).
    _safe_exec(_conn, "UPDATE requests SET stage='office_manager' WHERE stage='hr_processing'")
```

Стало (обе строки удалить целиком вместе с комментариями; в базе ноль заявок с этими этапами — переносить нечего).

Строку `_safe_exec(_conn, "CREATE UNIQUE INDEX IF NOT EXISTS ux_requests_external_id ...` и цикл добавления колонок НЕ трогать.

- [ ] **Step 8: Убедиться, что не осталось упоминаний**

Run (PowerShell):

```powershell
Set-Location C:\TravelmartIntegration
Select-String -Path backend\app\*.py,backend\app\**\*.py -Pattern 'ADMIN_HEAD|admin_head|ADMIN_REVIEW|HR_PROCESSING|raw_data'
```

Expected: пусто. Единственное исключение — если найдётся строка `'admin_review'` или `'hr_processing'` внутри уже удалённых мест, значит правка не доведена: доделать.

- [ ] **Step 9: Прогон всех тестов**

Run (PowerShell):

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
$py='C:\TravelmartIntegration\backend\.venv\Scripts\python.exe'
foreach ($t in 'test_backup.py','test_validation.py','test_finalize.py','test_visibility.py','test_module3.py','test_v40.py','test_ticketing.py') { & $py $t | Select-String 'ИТОГ' }
```

Expected: в каждом `FAIL=0` (у `test_v40.py` строка вида `===== ИТОГ: 19 OK, 0 FAIL =====`).

- [ ] **Step 10: Проверка риска — старая запись получателей с ключом `admin_head`**

Это единственное место, где удаление ключа встречается с уже сохранёнными данными. Создать временный файл `backend/_check_overrides.py`:

```python
# -*- coding: utf-8 -*-
"""Разовая проверка: сохранённые получатели с устаревшим ключом admin_head
не ломают заявку, а попытка записать такой ключ отклоняется понятной ошибкой.
Файл временный, в git не коммитится — удалить после прогона."""
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa
from fastapi import HTTPException
from app.models.db import SessionLocal
from app.models.models import Request, User, Role
from app.services.notify import notify_stage
from app.api.requests import set_notify_emails, _request_detail

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()
req = db.query(Request).first()
director = db.query(User).filter(User.role == Role.DIRECTOR).first()
saved = req.notify_overrides

# имитируем старую запись, сделанную до чистки
req.notify_overrides = {"admin_head": ["valentina.kabanova@medfarmu.ru"], "director": []}
db.commit()

print("=== 1. Карточка заявки открывается ===")
try:
    detail = _request_detail(db, req, director)
    check("карточка собралась без ошибки", detail is not None)
except Exception as exc:
    check("карточка собралась без ошибки", False, f"{exc.__class__.__name__}: {exc}")

print("=== 2. Письмо планируется, устаревший ключ игнорируется ===")
try:
    notify_stage(db, req, "director", "Проверка чистки", "Тело письма проверки.", None)
    db.commit()
    check("письмо запланировано без ошибки", True)
except Exception as exc:
    check("письмо запланировано без ошибки", False, f"{exc.__class__.__name__}: {exc}")

print("=== 3. Запись устаревшего ключа отклоняется ===")
try:
    set_notify_emails(req.id, {"admin_head": ["someone@medfarmu.ru"]}, db, director)
    check("запись admin_head отклонена", False, "исключения не было")
except HTTPException as exc:
    check("запись admin_head отклонена с 422", exc.status_code == 422, exc.status_code)

req.notify_overrides = saved
db.commit()
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
```

Run (PowerShell):

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'; $env:PYTHONIOENCODING='utf-8'
& 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' _check_overrides.py
```

Expected: `ИТОГО: OK=3, FAIL=0`.

Если `_request_detail` в `api/requests.py` называется иначе или принимает другие аргументы — посмотреть его настоящую сигнатуру в файле и вызвать правильно, а расхождение записать в отчёт. Смысл проверки менять нельзя.

- [ ] **Step 11: Удалить временный файл**

Run: `Remove-Item C:\TravelmartIntegration\backend\_check_overrides.py`

Убедиться, что `git status` не показывает `_check_overrides.py`.

- [ ] **Step 12: Проверить старт сервера начисто**

Сервер владельца на порту 8000 не трогать — поднять на свободном порту:

```powershell
Set-Location C:\TravelmartIntegration\backend
$env:PYTHONPATH='C:\TravelmartIntegration\backend'
Start-Process 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' -ArgumentList '-m','uvicorn','app.main:app','--port','8124' -RedirectStandardError "$env:TEMP\srv.txt" -PassThru -WindowStyle Hidden
Start-Sleep -Seconds 10
Get-Content "$env:TEMP\srv.txt" -Encoding UTF8 | Select-Object -Last 8
```

Expected: `Application startup complete` и `Uvicorn running`, без исключений (значит `seed.py` без Кабановой отработал). После проверки процесс остановить (`Stop-Process -Id <PID> -Force`).

- [ ] **Step 13: Подготовить команду удаления учётки для владельца**

Учётную запись Кабановой из базы НЕ удалять. Вместо этого записать в отчёт готовую команду, чтобы владелец мог применить её сам:

```powershell
Set-Location C:\TravelmartIntegration\backend
& 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' -c "import sqlite3; c=sqlite3.connect('mfo.db'); print('удалено строк:', c.execute(\"DELETE FROM users WHERE email='valentina.kabanova@medfarmu.ru'\").rowcount); c.commit(); c.close()"
```

Дополнительно выяснить и записать в отчёт: есть ли в базе решения (`decisions`) или заявки, связанные с этим пользователем — если да, владельцу об этом надо сказать до удаления. Проверить так:

```powershell
Set-Location C:\TravelmartIntegration\backend
& 'C:\TravelmartIntegration\backend\.venv\Scripts\python.exe' -c "import sqlite3; c=sqlite3.connect('mfo.db'); u=c.execute(\"SELECT id FROM users WHERE email='valentina.kabanova@medfarmu.ru'\").fetchone(); print('id:', u); print('решений:', c.execute('SELECT count(*) FROM decisions WHERE user_id=?', (u[0],)).fetchone() if u else 'нет пользователя'); c.close()"
```

- [ ] **Step 14: Коммит**

```bash
git add backend/app/models/models.py backend/app/services/seed.py backend/app/services/notify.py backend/app/api/requests.py backend/app/main.py
git commit -m "refactor(чистка): убраны роль админ-отдела, этапы admin_review и hr_processing, мёртвые подписи и поле raw_data"
```

---

## Task 2: Интерфейс

**Files:**
- Modify: `frontend/src/scenes.tsx`

**Interfaces:**
- Consumes: ничего от задачи 1 — здесь свои строковые литералы этапов.
- Produces: ничего для других задач.

- [ ] **Step 1: Подбор фона карточки — `frontend/src/scenes.tsx`, функция `StageBackground`**

Было:

```tsx
export function StageBackground({ stage }: { stage: string }) {
  switch (stage) {
    case 'admin_review':
    case 'dept_head_review':
      return <OfficeScene variant="evening" />   // вечер: заявка создана, мечта близко
    case 'director_review':
      return <OfficeScene variant="night" />     // ночь: решение за директором
    case 'office_manager':
    case 'hr_processing':
      return <SceneLuxuryJet />                  // элитный джет над мегаполисами на закате
```

Стало:

```tsx
export function StageBackground({ stage }: { stage: string }) {
  switch (stage) {
    case 'dept_head_review':
      return <OfficeScene variant="evening" />   // вечер: заявка создана, мечта близко
    case 'director_review':
      return <OfficeScene variant="night" />     // ночь: решение за директором
    case 'office_manager':
      return <SceneLuxuryJet />                  // элитный джет над мегаполисами на закате
```

Ветку `case 'closed':` НЕ трогать — этап `closed` в коде остаётся.

- [ ] **Step 2: Подбор баннера — `frontend/src/scenes.tsx`, функция `StageBanner`**

Было:

```tsx
export function StageBanner({ stage }: { stage: string }) {
  switch (stage) {
    case 'admin_review':
      return <BannerAdmin />
    case 'director_review':
      return <BannerDirector />
    case 'office_manager':
    case 'hr_processing':
      return <BannerPacked />
```

Стало:

```tsx
export function StageBanner({ stage }: { stage: string }) {
  switch (stage) {
    case 'director_review':
      return <BannerDirector />
    case 'office_manager':
      return <BannerPacked />
```

**Важно:** компонент `BannerAdmin` НЕ удалять — он остаётся значением ветки `default` в конце этой же функции, то есть используется. Внешний вид не меняется: этап `dept_head_review` и раньше попадал в `default` и показывал этот же баннер.

- [ ] **Step 3: Сборка интерфейса**

Run (PowerShell): `Set-Location C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка проходит, ни одной строки `error TS`.

- [ ] **Step 4: Убедиться, что упоминаний не осталось**

Run (PowerShell): `Select-String -Path C:\TravelmartIntegration\frontend\src\*.tsx,C:\TravelmartIntegration\frontend\src\*.ts -Pattern "admin_review|hr_processing|admin_head"`
Expected: пусто.

- [ ] **Step 5: Коммит**

```bash
git add frontend/src/scenes.tsx frontend/dist
git commit -m "refactor(чистка): убраны недостижимые ветки admin_review и hr_processing в подборе сцен"
```

Если `frontend/dist` в `.gitignore` — добавить только `frontend/src/scenes.tsx`. **Проверить, а не предполагать:** `git check-ignore frontend/dist`.

---

## Self-Review

**Покрытие спеки:**
- Роль административного отдела (4 файла) → Task 1, шаги 1, 4, 5, 6.
- Два мёртвых этапа + строки переноса → Task 1, шаги 2 и 7.
- Мёртвые мелочи: подписи `Decision.CLOSED` → шаги 5 и 6; поле `raw_data` → шаг 3; ветки интерфейса → Task 2.
- «Что остаётся намеренно» → зафиксировано в Global Constraints и повторено по месту (шаг 2: `CLOSED` не трогать; Task 2 шаг 1: `closed` не трогать; Task 2 шаг 2: `BannerAdmin` не удалять).
- Риск с сохранёнными получателями → Task 1, шаг 10 (три проверки: карточка, письмо, отклонение записи).
- Проверки из спеки: тесты → шаг 9; поиск остатков → шаги 8 и Task 2 шаг 4; сборка интерфейса → Task 2 шаг 3; старт сервера начисто → шаг 12.
- Учётка Кабановой не удаляется, команда передаётся владельцу → шаг 13.
- Обновление файла «Доступы к сервису командировок.xlsx» — вне кода, вынесено в отчёт итогов (не задача исполнителя).

**Скан заглушек:** «TBD/TODO» нет; в каждом шаге, меняющем код, приведены полные фрагменты «было/стало».

**Согласованность имён:** удаляемые имена (`Role.ADMIN_HEAD`, `Stage.ADMIN_REVIEW`, `Stage.HR_PROCESSING`, `Request.raw_data`, ключ `"admin_head"`) названы одинаково в File Structure, шагах и проверках. Имена, которые остаются (`Stage.CLOSED`, `Decision.CLOSED`, `Role.HR`, `BannerAdmin`), перечислены в ограничениях и защищены отдельными предупреждениями в шагах.

**Замеченное при написании плана:** в `StageBanner` ветка `default` возвращает `BannerAdmin`, поэтому удаление `case 'admin_review'` не меняет внешний вид — этап руководителя отдела и сейчас попадает в `default` и показывает тот же баннер. Это проверено по коду, а не предположено; предупреждение вставлено прямо в шаг, чтобы исполнитель не удалил компонент заодно.
