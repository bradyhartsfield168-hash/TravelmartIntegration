# Переработка внешнего вида портала — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** привести портал согласования командировок к строгому деловому виду: меню слева с плитками сводки, карточка заявки в две колонки, два новых экрана (справочник, журнал) и роль администратора; убрать полноэкранные SVG-пейзажи.

**Architecture:** остаёмся на Ant Design 5 — палитра и плотность задаются его темой в `main.tsx`, свой CSS сокращается до тонкого слоя. Рамка приложения переезжает с верхнего меню на боковое (`App.tsx`). Плитки сводки считаются в браузере из уже загруженного `/api/requests` — новых запросов не добавляем. Два новых экрана получают свои эндпоинты с проверкой роли на сервере.

**Tech Stack:** React 18 + TypeScript + Ant Design 5 + react-router 6 + dayjs (фронтенд); FastAPI + SQLAlchemy + SQLite (сервер).

**Спека:** `docs/superpowers/specs/2026-07-29-ui-redesign-design.md`

## Global Constraints

- Комментарии в коде и все тексты интерфейса — **на русском** (правило проекта, CLAUDE.md разд. 10).
- Палитра (значение → цвет, декоративного применения нет): синий `#1e56c8` — действия, активный пункт меню, ссылки, «В процессе»; светло-синий `#e8efff` — фон активного пункта и метки; зелёный `#1a7f43` — только «Завершено»/«Согласовано»; янтарный `#96610a` на фоне `#fff4e0` — только превышение лимита и «требуется пояснение»; красный `#e03a4e` на фоне `#fdeaec` — только отказ, ошибка, опасная кнопка; фон страницы `#f6f8fc`, карточки белые, границы `#e4eaf4`; текст `#17233a`, вторичный `#64748b`.
- Шрифт: `-apple-system, 'Segoe UI', Roboto, Arial, sans-serif`. Несуществующий `Inter` из списка убрать.
- Плотность: таблицы Ant Design в размере `small`, строка ~36 px, отступы карточек 16 px, ширина контента до 1440 px.
- Анимации разрешены (правило прежнего исполнителя снято владельцем 2026-07-29). `theme.token.motion: false` убирается. В `main.tsx` оставить комментарий, что запрет был из-за размытия на удалённом рабочем столе — чтобы причина не потерялась.
- Видимая рамка фокуса при переходе по Tab обязательна (`:focus-visible`), убирать её нельзя.
- Не добавлять новых `!important`-заплаток поверх Ant Design: что настраивается темой — настраивается темой.
- Все уведомления на страницах — только через `AntdApp.useApp()` (правило проекта: статический `message` не получает тему).
- Тесты сервера пишутся в стиле проекта: самостоятельный скрипт `backend/test_*.py` с функцией `check()` и `sys.exit(1 if fail else 0)`. Pytest в проекте не используется.
- Запуск тестов и сервера — питоном из виртуального окружения: `C:\TravelmartIntegration\backend\.venv\Scripts\python.exe`, при `PYTHONPATH=C:\TravelmartIntegration\backend` и рабочей папке `backend`.
- Фронтенд тестами не покрыт: проверка каждой фронтендной задачи — `npm run build` без ошибок TypeScript.
- Портал перезапускает владелец вручную; после правок фронтенда обязателен `npm run build` (сервер отдаёт собранный `frontend/dist`).

---

## Файловая структура

**Фронтенд**

| Файл | Ответственность | Что с ним делаем |
|---|---|---|
| `frontend/src/main.tsx` | тема Ant Design (палитра, плотность, шрифт) | переписать блок `theme` |
| `frontend/src/index.css` | тонкий слой своих стилей | ужать: убрать градиенты, пейзажные обёртки, ярусы переходов |
| `frontend/src/App.tsx` | рамка: боковое меню, шапка, маршруты | переписать |
| `frontend/src/menu.ts` | **создать**: пункты меню по роли (одно место правды) | создать |
| `frontend/src/summary.ts` | **создать**: расчёт плиток сводки из списка заявок | создать |
| `frontend/src/limits-ui.ts` | **создать**: «код → человеческий текст/цвет» для лимитов | создать (сейчас дублируется в двух страницах) |
| `frontend/src/pages/RequestsList.tsx` | список заявок + плитки | переписать раскладку |
| `frontend/src/pages/RequestDetail.tsx` | карточка заявки | раскладка в две колонки |
| `frontend/src/pages/RequestNew.tsx` | форма создания | группы полей, ширина, гашение полей |
| `frontend/src/pages/EmployeesPage.tsx` | **создать**: справочник сотрудников | создать |
| `frontend/src/pages/JournalPage.tsx` | **создать**: журнал по системе (админ) | создать |
| `frontend/src/scenes.tsx` | SVG-пейзажи | **удалить целиком** |

**Сервер**

| Файл | Ответственность | Что с ним делаем |
|---|---|---|
| `backend/app/models/models.py` | роли | добавить `Role.ADMIN` |
| `backend/app/services/visibility.py` | охват заявок по ролям | админ — как HR |
| `backend/app/api/employees.py` | **создать**: `GET /api/employees` | создать |
| `backend/app/api/admin.py` | **создать**: `GET /api/admin/audit`, `GET /api/admin/notifications` | создать |
| `backend/app/main.py` | подключение роутеров | +2 строки |
| `backend/set_role.py` | **создать**: выдать роль учётке вручную (до AD) | создать |
| `backend/test_module15.py` | **создать**: тест прав новых эндпоинтов | создать |

---

## ЧАСТЬ 1 — основа и рамка приложения

### Task 1: Тема, палитра и чистка стилей

**Files:**
- Modify: `frontend/src/main.tsx:15-51` (блок `theme`)
- Modify: `frontend/src/index.css` (переписать целиком)

**Interfaces:**
- Consumes: ничего
- Produces: CSS-переменные `--brand-blue`, `--brand-red`, `--ok`, `--warn`, `--line`, `--ink`, `--muted`, `--page-bg`; классы `.page-title`, `.tile`, `.tile-active` — их используют Task 2, 3, 4, 6, 10.

- [ ] **Step 1: Переписать тему в `main.tsx`**

Заменить объект `theme` (строки 17–43) на:

```tsx
      theme={{
        // Деловая тема: цвет = смысл. Синий — действия, зелёный — завершено,
        // янтарный — превышение лимита, красный — только ошибки и отказы.
        token: {
          colorPrimary: '#1e56c8',
          colorInfo: '#1e56c8',
          colorLink: '#1e56c8',
          colorSuccess: '#1a7f43',
          colorWarning: '#96610a',
          colorError: '#e03a4e',
          borderRadius: 6,
          colorBgLayout: '#f6f8fc',
          fontFamily: "-apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
          fontSize: 14,
          colorText: '#17233a',
          colorTextSecondary: '#64748b',
          colorBorderSecondary: '#e4eaf4',
        },
        components: {
          Layout: { headerBg: '#ffffff', headerHeight: 56, headerPadding: '0 20px',
                    siderBg: '#ffffff', bodyBg: '#f6f8fc' },
          Menu: { itemHeight: 38, itemSelectedBg: '#e8efff', itemSelectedColor: '#1e56c8',
                  itemMarginInline: 8, iconSize: 15 },
          Card: { borderRadiusLG: 8, headerFontSize: 14, paddingLG: 16 },
          Table: { headerBg: '#f8fafd', headerColor: '#475569', rowHoverBg: '#f3f7ff',
                   cellPaddingBlockSM: 8, borderColor: '#eef2f8' },
          Button: { controlHeight: 34, fontWeight: 500 },
          Tag: { borderRadiusSM: 10 },
          Steps: { iconSize: 22 },
        },
      }}
```

Строку `motion: false` не переносить. Вместо неё над блоком `token` оставить комментарий:

```tsx
        // Анимации Ant Design включены. Прежде они глушились (motion: false):
        // на удалённом рабочем столе (RDP) всплывающие уведомления размывались.
        // Запрет снят владельцем 2026-07-29. Если на RDP вернётся «мыло» —
        // глушить точечно только уведомления, а не всю тему.
```

- [ ] **Step 2: Переписать `index.css` целиком**

```css
/* ============================================================
   Фирменный слой поверх темы Ant Design. Всё, что можно задать
   темой (main.tsx), здесь НЕ дублируется. Цвет = смысл:
   синий — действия, зелёный — завершено, янтарный — превышение,
   красный — только отказ и ошибка.
   ============================================================ */

:root {
  --brand-blue: #1e56c8;
  --brand-blue-soft: #e8efff;
  --brand-red: #e03a4e;
  --ok: #1a7f43;
  --warn: #96610a;
  --ink: #17233a;
  --muted: #64748b;
  --line: #e4eaf4;
  --page-bg: #f6f8fc;
}

body {
  margin: 0;
  background: var(--page-bg);
  color: var(--ink);
  -webkit-font-smoothing: antialiased;
}

/* Заголовок страницы: тонкая синяя черта под текстом (без градиентов) */
.page-title {
  position: relative;
  padding-bottom: 6px !important;
}
.page-title::after {
  content: '';
  position: absolute;
  left: 0; bottom: 0;
  width: 48px; height: 2px;
  border-radius: 1px;
  background: var(--brand-blue);
}

/* Логотип в шапке — остаётся, владельцу нравится */
.brand-badge {
  width: 30px; height: 30px;
  border-radius: 8px;
  background: var(--brand-blue);
  color: #fff;
  display: flex; align-items: center; justify-content: center;
  font-size: 16px;
  flex-shrink: 0;
}

/* Плитки сводки над таблицей заявок */
.tile {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 10px 14px;
  min-width: 150px;
  flex: 1;
  cursor: default;
}
.tile-clickable { cursor: pointer; }
.tile-clickable:hover { border-color: #c9d8f2; }
.tile-active { border-color: var(--brand-blue); background: var(--brand-blue-soft); }
.tile-value { font-size: 22px; font-weight: 600; line-height: 1.1; }
.tile-label { font-size: 12px; color: var(--muted); }

/* Строка таблицы под курсором — синяя полоска слева (была красная) */
.ant-table-tbody > tr:hover > td:first-child {
  box-shadow: inset 3px 0 0 var(--brand-blue);
}

/* Доступность: видимая рамка при переходе по Tab. НЕ УБИРАТЬ. */
:focus-visible {
  outline: 2px solid var(--brand-blue);
  outline-offset: 2px;
}

/* Страница входа */
.login-bg {
  min-height: 100vh;
  display: flex; align-items: center; justify-content: center;
  background:
    radial-gradient(900px 480px at 85% -5%, rgba(30, 86, 200, 0.10) 0%, transparent 60%),
    radial-gradient(rgba(30, 86, 200, 0.07) 1px, transparent 1px) 0 0 / 26px 26px,
    var(--page-bg);
  padding: 24px;
}
.login-card {
  width: 400px;
  box-shadow: 0 8px 30px rgba(18, 63, 155, 0.10) !important;
}
```

Из старого файла НЕ переносить: три яруса переходов с `!important`, `.app-header::before` (сине-красная полоска), `.scene-bg` / `.scene-fg` / `.scene-dark` и все правила под них, `.stage-banner`, `.nav-light` с анимацией, блок глушения анимаций уведомлений.

- [ ] **Step 3: Убрать сине-красную рамку карточки входа**

В `frontend/src/pages/LoginPage.tsx` строка 36 — уменьшить логотип под новую тему:

```tsx
          <div className="brand-badge" style={{ width: 44, height: 44, fontSize: 22, margin: '0 auto' }}><span>✈</span></div>
```

- [ ] **Step 4: Проверить сборку**

Run: `cd C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка проходит; TypeScript-ошибок нет. Ошибки вида «`SceneDawnOcean` is declared but never read» на этом шаге появиться не должны — страницы пока не тронуты.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/main.tsx frontend/src/index.css frontend/src/pages/LoginPage.tsx
git commit -m "feat(вид): деловая тема Ant Design и чистый слой стилей вместо градиентов"
```

---

### Task 2: Рамка приложения — боковое меню

**Files:**
- Create: `frontend/src/menu.ts`
- Modify: `frontend/src/App.tsx` (переписать целиком)

**Interfaces:**
- Consumes: классы `.brand-badge` из Task 1.
- Produces: `menuItemsFor(role: string): MenuItem[]` — используется в `App.tsx`; маршруты `/employees` и `/journal` — их страницы создаёт Task 10.

- [ ] **Step 1: Создать `frontend/src/menu.ts`**

```ts
// Пункты бокового меню по роли — одно место правды для рамки приложения.
// Пункта «Создать заявку» здесь нет намеренно: меню отвечает на вопрос
// «где смотреть», а создание — действие, его кнопка живёт на странице «Заявки».

export interface MenuItem {
  key: string      // путь маршрута
  label: string
}

export function menuItemsFor(role: string | undefined): MenuItem[] {
  const items: MenuItem[] = [
    { key: '/', label: 'Заявки' },
    { key: '/employees', label: 'Справочник сотрудников' },
  ]
  // Общий журнал показывает чужие заявки и адреса — обходит разграничение
  // видимости, поэтому только администратору.
  if (role === 'admin') items.push({ key: '/journal', label: 'Журнал' })
  return items
}
```

- [ ] **Step 2: Переписать `frontend/src/App.tsx`**

```tsx
// Рамка приложения: узкая шапка, боковое меню, страницы, защита «только для вошедших».
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Button, Layout, Menu, Space, Tag, Typography } from 'antd'
import LoginPage from './pages/LoginPage'
import RequestsList from './pages/RequestsList'
import RequestNew from './pages/RequestNew'
import RequestDetailPage from './pages/RequestDetail'
import EmployeesPage from './pages/EmployeesPage'
import JournalPage from './pages/JournalPage'
import { menuItemsFor } from './menu'
import type { User } from './api'

function Shell() {
  const navigate = useNavigate()
  const location = useLocation()
  const token = localStorage.getItem('token')
  const user: User | null = JSON.parse(localStorage.getItem('user') ?? 'null')

  if (!token) return <Navigate to="/login" replace />

  const logout = () => {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    navigate('/login')
  }

  // Подсветка пункта меню: карточка заявки и создание относятся к разделу «Заявки»
  const selected = location.pathname.startsWith('/requests') ? '/' : location.pathname

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Layout.Header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                              borderBottom: '1px solid #e4eaf4', position: 'sticky', top: 0, zIndex: 100 }}>
        <Space size={10} style={{ cursor: 'pointer' }} onClick={() => navigate('/')}>
          <div className="brand-badge"><span>✈</span></div>
          <Typography.Text strong style={{ fontSize: 15 }}>Командировки</Typography.Text>
        </Space>
        <Space size={10}>
          {user && (
            <>
              <Typography.Text strong>{user.full_name}</Typography.Text>
              <Tag color="blue" style={{ marginInlineEnd: 0 }}>{user.role_title}</Tag>
            </>
          )}
          <Button size="small" onClick={logout}>Выйти</Button>
        </Space>
      </Layout.Header>
      <Layout>
        <Layout.Sider width={220} theme="light" style={{ borderRight: '1px solid #e4eaf4' }}>
          <Menu mode="inline" selectedKeys={[selected]} style={{ borderInlineEnd: 'none', paddingTop: 8 }}
                items={menuItemsFor(user?.role).map((m) => ({ key: m.key, label: m.label }))}
                onClick={({ key }) => navigate(key)} />
        </Layout.Sider>
        <Layout.Content style={{ padding: 20, maxWidth: 1440, width: '100%' }}>
          <Outlet />
        </Layout.Content>
      </Layout>
    </Layout>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<Shell />}>
          <Route path="/" element={<RequestsList />} />
          <Route path="/requests/new" element={<RequestNew />} />
          <Route path="/requests/:id" element={<RequestDetailPage />} />
          <Route path="/employees" element={<EmployeesPage />} />
          <Route path="/journal" element={<JournalPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
```

- [ ] **Step 3: Создать заглушки страниц, чтобы сборка проходила**

`frontend/src/pages/EmployeesPage.tsx`:

```tsx
// Справочник сотрудников — наполняется в задаче 10.
export default function EmployeesPage() {
  return <div>Справочник сотрудников</div>
}
```

`frontend/src/pages/JournalPage.tsx`:

```tsx
// Журнал по системе (только администратор) — наполняется в задаче 10.
export default function JournalPage() {
  return <div>Журнал</div>
}
```

- [ ] **Step 4: Проверить сборку и глазами**

Run: `cd C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка проходит.

Затем открыть портал и убедиться: меню слева видно, пункт «Журнал» у обычных ролей отсутствует, клик по пунктам переключает страницы, шапка не уехала.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/App.tsx frontend/src/menu.ts frontend/src/pages/EmployeesPage.tsx frontend/src/pages/JournalPage.tsx
git commit -m "feat(вид): боковое меню вместо верхнего, пункты по роли"
```

---

### Task 3: Плитки сводки и чистый список заявок

**Files:**
- Create: `frontend/src/summary.ts`
- Modify: `frontend/src/pages/RequestsList.tsx` (переписать целиком)

**Interfaces:**
- Consumes: `RequestItem` из `api.ts`; классы `.tile*` из Task 1.
- Produces: `summaryTiles(rows, role): Tile[]` — используется только страницей списка.

- [ ] **Step 1: Создать `frontend/src/summary.ts`**

```ts
// Плитки сводки над таблицей заявок. Считаются из уже загруженного списка
// /api/requests — отдельных запросов к серверу не требуется.
import dayjs from 'dayjs'
import type { RequestItem } from './api'

export interface Tile {
  key: string
  label: string
  value: number
  tone?: 'primary' | 'warn'   // primary — синяя рамка, warn — янтарное число
  tab?: string                // на какую вкладку переключить по клику
}

const isOverLimit = (r: RequestItem) =>
  r.limit_result?.overall === 'exceeded' || r.needs_fact_explanation

const doneLast30 = (r: RequestItem) =>
  r.status === 'Завершено' && dayjs(r.updated_at).isAfter(dayjs().subtract(30, 'day'))

export function summaryTiles(rows: RequestItem[], role: string | undefined): Tile[] {
  const mine = rows.filter((r) => r.is_mine)
  const queue = rows.filter((r) => r.in_my_queue)

  if (role === 'dept_head') {
    return [
      { key: 'queue', label: 'Ждут моего решения', value: queue.length, tone: 'primary', tab: 'queue' },
      { key: 'work', label: 'В работе в отделе', value: rows.filter((r) => r.status === 'В процессе').length, tab: 'all' },
      { key: 'over', label: 'С превышением лимита', value: rows.filter(isOverLimit).length, tone: 'warn', tab: 'all' },
      { key: 'done', label: 'Завершено за 30 дней', value: rows.filter(doneLast30).length, tab: 'all' },
    ]
  }
  if (role === 'director') {
    return [
      { key: 'queue', label: 'Ждут моего решения', value: queue.length, tone: 'primary', tab: 'queue' },
      { key: 'over', label: 'Из них с превышением', value: queue.filter(isOverLimit).length, tone: 'warn', tab: 'queue' },
      { key: 'mine', label: 'Мои заявки', value: mine.length, tab: 'mine' },
    ]
  }
  if (role === 'hr' || role === 'office_manager' || role === 'admin') {
    return [
      { key: 'ticketing', label: 'Ждут оформления', value: rows.filter((r) => r.stage === 'office_manager').length, tone: 'primary', tab: 'all' },
      { key: 'work', label: 'В работе', value: rows.filter((r) => r.status === 'В процессе').length, tab: 'all' },
      { key: 'stopped', label: 'Остановлены (нужно пояснение)', value: rows.filter((r) => r.needs_fact_explanation).length, tone: 'warn', tab: 'all' },
      { key: 'done', label: 'Завершено за 30 дней', value: rows.filter(doneLast30).length, tab: 'all' },
    ]
  }
  // Сотрудник
  return [
    { key: 'work', label: 'Мои в работе', value: mine.filter((r) => r.status === 'В процессе').length, tone: 'primary', tab: 'mine' },
    { key: 'done', label: 'Завершено', value: mine.filter((r) => r.status === 'Завершено').length, tab: 'mine' },
    { key: 'rejected', label: 'Отказано', value: mine.filter((r) => r.status === 'Согласование невозможно').length, tab: 'mine' },
  ]
}
```

- [ ] **Step 2: Переписать `RequestsList.tsx`**

Изменения относительно нынешнего файла:
1. убрать импорт `SceneDawnOcean` и обёртки `<div className="scene-bg">` / `<div className="scene-fg scene-dark">`;
2. вкладку сделать управляемой (`activeKey` + `setActiveKey`), чтобы плитки могли переключать вкладку;
3. над карточкой с таблицей вывести ряд плиток;
4. таблицы — в размере `small`.

```tsx
// Список заявок: плитки сводки + вкладки по роли + фильтр по отделу и поиск по ФИО
import { useEffect, useMemo, useState } from 'react'
import { Button, Card, Input, Select, Space, Table, Tabs, Tag, Typography } from 'antd'
import { Link, useNavigate } from 'react-router-dom'
import dayjs from 'dayjs'
import { api, type RequestItem, type User } from '../api'
import { summaryTiles } from '../summary'

const statusColor: Record<string, string> = {
  'В процессе': 'blue', 'Завершено': 'green', 'Согласование невозможно': 'red',
}

export default function RequestsList() {
  const [rows, setRows] = useState<RequestItem[]>([])
  const [loading, setLoading] = useState(true)
  const [dept, setDept] = useState<string | undefined>()
  const [query, setQuery] = useState('')
  const navigate = useNavigate()
  const me: User | null = JSON.parse(localStorage.getItem('user') ?? 'null')
  const role = me?.role
  const hasQueue = role === 'dept_head' || role === 'director'
  const hasAll = role === 'dept_head' || role === 'hr' || role === 'office_manager' || role === 'admin'
  const allTabLabel = role === 'dept_head' ? 'Заявки отдела' : 'Все заявки'
  const [activeKey, setActiveKey] = useState(hasQueue ? 'queue' : hasAll ? 'all' : 'mine')

  useEffect(() => {
    api.get<RequestItem[]>('/requests').then(({ data }) => setRows(data)).finally(() => setLoading(false))
  }, [])

  const departments = useMemo(
    () => Array.from(new Set(rows.map((r) => r.department).filter((d): d is string => !!d))).sort(),
    [rows])

  const allFiltered = useMemo(() => rows.filter((r) =>
    (!dept || r.department === dept) &&
    (!query.trim() || r.employee_name.toLowerCase().includes(query.trim().toLowerCase()))
  ), [rows, dept, query])

  const tiles = useMemo(() => summaryTiles(rows, role), [rows, role])

  const columns = [
    { title: '№', dataIndex: 'id', width: 60 },
    { title: '№ на сайте', dataIndex: 'external_id', width: 110, render: (v: string | null) => v ?? '—' },
    { title: 'Сотрудник', dataIndex: 'employee_name',
      render: (v: string, r: RequestItem) => <Link to={`/requests/${r.id}`}>{v}</Link> },
    { title: 'Отдел', dataIndex: 'department', width: 160, render: (v: string | null) => v ?? '—' },
    { title: 'Куда', render: (_: unknown, r: RequestItem) => `${r.destination_country}, ${r.destination_city}` },
    { title: 'Даты', render: (_: unknown, r: RequestItem) =>
        `${dayjs(r.date_start).format('DD.MM.YYYY')} — ${dayjs(r.date_end).format('DD.MM.YYYY')}` },
    { title: 'Этап', dataIndex: 'stage_title' },
    { title: 'Статус', dataIndex: 'status', width: 200,
      render: (v: string, r: RequestItem) => (<>
        <Tag color={statusColor[v]}>{v}</Tag>
        {r.returned_by_director && r.status === 'В процессе' && <Tag>возвращена директором</Tag>}
      </>) },
  ]

  const renderTable = (data: RequestItem[]) => (
    <Table<RequestItem> rowKey="id" size="small" loading={loading} dataSource={data} columns={columns}
      onRow={(r) => ({ onClick: () => navigate(`/requests/${r.id}`), style: { cursor: 'pointer' } })} />
  )

  const tabs = [
    { key: 'mine', label: 'Мои заявки', children: renderTable(rows.filter((r) => r.is_mine)) },
    ...(hasQueue ? [{ key: 'queue', label: 'На согласовании у меня',
        children: renderTable(rows.filter((r) => r.in_my_queue)) }] : []),
    ...(hasAll ? [{ key: 'all', label: allTabLabel, children: (
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Space wrap>
            <Select allowClear placeholder="Отдел" style={{ minWidth: 220 }} value={dept}
              onChange={setDept} options={departments.map((d) => ({ value: d }))} />
            <Input.Search allowClear placeholder="Поиск по ФИО" style={{ width: 260 }}
              onChange={(e) => setQuery(e.target.value)} />
          </Space>
          {renderTable(allFiltered)}
        </Space>) }] : []),
  ]

  return (
    <>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <Typography.Title level={4} className="page-title" style={{ margin: 0 }}>
          Заявки на командировки</Typography.Title>
        <Button type="primary" onClick={() => navigate('/requests/new')}>Создать заявку</Button>
      </div>

      <Space size={12} style={{ display: 'flex', marginBottom: 16 }} wrap>
        {tiles.map((t) => (
          <div key={t.key}
            className={`tile${t.tab ? ' tile-clickable' : ''}${t.tab === activeKey && t.tone === 'primary' ? ' tile-active' : ''}`}
            onClick={() => t.tab && setActiveKey(t.tab)}>
            <div className="tile-value" style={{ color: t.tone === 'warn' && t.value > 0 ? 'var(--warn)' : undefined }}>
              {t.value}</div>
            <div className="tile-label">{t.label}</div>
          </div>
        ))}
      </Space>

      <Card styles={{ body: { padding: tabs.length > 1 ? 16 : 0 } }}>
        {tabs.length > 1
          ? <Tabs activeKey={activeKey} onChange={setActiveKey} items={tabs} />
          : renderTable(rows.filter((r) => r.is_mine))}
      </Card>
    </>
  )
}
```

- [ ] **Step 3: Проверить сборку**

Run: `cd C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка проходит.

- [ ] **Step 4: Проверить глазами под двумя ролями**

Войти как `dept.head@medfarmu.ru` — видны 4 плитки, клик по «Ждут моего решения» переключает вкладку. Войти как `nikolay.bordey@medfarmu.ru` — 3 плитки, вкладки «Все заявки» нет.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/summary.ts frontend/src/pages/RequestsList.tsx
git commit -m "feat(вид): плитки сводки по роли и чистый список заявок без пейзажа"
```

---

## ЧАСТЬ 2 — карточка заявки

### Task 4: Карточка в две колонки

**Files:**
- Modify: `frontend/src/pages/RequestDetail.tsx` (раскладка и лента этапов)

**Interfaces:**
- Consumes: `RequestDetail`, `AvailableAction` из `api.ts`.
- Produces: ничего для других задач.

- [ ] **Step 1: Убрать пейзаж и фоновые обёртки**

Удалить импорт `StageBackground` / `StageBanner` из `../scenes`, а также обёртки `<div className="scene-bg">`, `<div className="scene-fg …">` и класс `scene-dark` со всех элементов страницы.

- [ ] **Step 2: Разложить содержимое в две колонки**

Заменить нынешнюю вертикальную ленту карточек на сетку. Шапка — над колонками, кнопки решения справа в шапке:

```tsx
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
        <Typography.Title level={4} className="page-title" style={{ margin: 0 }}>
          Заявка №{req.id} — {req.employee_name}
        </Typography.Title>
        <Tag color={statusColor[req.status]}>{req.status}</Tag>
        <div style={{ marginLeft: 'auto' }}>
          <Space wrap>
            {!isEmployee && <Button onClick={() => setNotifyOpen(true)}>Получатели писем</Button>}
            {req.stage === 'office_manager' && (
              <Button href={TRAVELMART_URL} target="_blank" rel="noopener noreferrer">
                Перейти в TravelMart ↗
              </Button>
            )}
            {actions.map((a) => (
              <Button key={a.action} type="primary" danger={dangerActions.has(a.action)}
                onClick={() => { setModal(a); setComment('') }}>
                {a.title}
              </Button>
            ))}
          </Space>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 16, alignItems: 'flex-start', flexWrap: 'wrap' }}>
        <div style={{ flex: '2 1 560px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Данные заявки, Проверка лимитов, Фактическая бронь, Оформление командировки */}
        </div>
        <div style={{ flex: '1 1 320px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Ход согласования, Документы, вкладки Письма/Журнал */}
        </div>
      </div>
```

Левая колонка (в этом порядке): карточка «Данные заявки» → «Проверка лимитов» → «Фактические данные брони» → «Оформление командировки» (только при `officeStage`). Правая колонка: «Ход согласования» → «Документы» → вкладки «Письма»/«Журнал действий» (обе — только если `!isEmployee`).

Карточка «Действия на этапе» удаляется целиком: кнопки переехали в шапку, а инструкция офис-менеджера остаётся внутри карточки «Оформление командировки» как `Alert`.

- [ ] **Step 3: Сделать ленту этапов вертикальной и кликабельной для всех**

В карточке «Ход согласования» у `<Steps>` добавить `direction="vertical"` и `size="small"`, а обработчик клика снять с проверки роли:

```tsx
        <Steps
          direction="vertical"
          size="small"
          current={currentIdx === -1 ? req.timeline.length : currentIdx}
          onChange={(idx) => setStageView(idx)}
          items={/* без изменений */}
        />
```

- [ ] **Step 4: Данные заявки — плоским списком**

Заменить `<Descriptions bordered column={2} size="small">` на `<Descriptions column={2} size="small" colon={false}>` (без рамок). Состав полей не менять.

- [ ] **Step 5: Проверить сборку**

Run: `cd C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка проходит. Если TypeScript ругается на неиспользуемый импорт `StageBanner` — значит, шаг 1 выполнен не полностью.

- [ ] **Step 6: Проверить глазами**

Открыть заявку на этапе директора под учёткой директора: кнопки «Согласовать»/«Не согласовать» — в шапке; данные и лимиты слева; ход согласования, документы и вкладки — справа; клик по этапу открывает окно с деталями. Открыть ту же заявку под сотрудником-командируемым: справа только «Ход согласования», писем и журнала нет.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/pages/RequestDetail.tsx
git commit -m "feat(вид): карточка заявки в две колонки, кнопки решения в шапке, лента этапов вертикально"
```

---

### Task 5: Удалить пейзажи

**Files:**
- Delete: `frontend/src/scenes.tsx`
- Modify: `frontend/src/pages/RequestNew.tsx` (снять импорт сцены и обёртки)

**Interfaces:**
- Consumes: ничего
- Produces: ничего

- [ ] **Step 1: Убрать сцену из формы создания**

В `RequestNew.tsx` удалить импорт `SceneOfficeWide` из `../scenes`, обёртки `<div className="scene-bg">…</div>` и `<div className="scene-fg">`.

- [ ] **Step 2: Убедиться, что сцены больше нигде не используются**

Run: `cd C:\TravelmartIntegration; grep -rn "scenes" frontend/src --include=*.tsx --include=*.ts`
Expected: ни одной строки.

- [ ] **Step 3: Удалить файл**

```bash
git rm frontend/src/scenes.tsx
```

- [ ] **Step 4: Проверить сборку**

Run: `cd C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка проходит.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/RequestNew.tsx
git commit -m "refactor(вид): удалены полноэкранные SVG-пейзажи (1040 строк)"
```

---

## ЧАСТЬ 3 — форма создания заявки

### Task 6: Группы полей, ширина, гашение ненужных полей

**Files:**
- Create: `frontend/src/limits-ui.ts`
- Modify: `frontend/src/pages/RequestNew.tsx`
- Modify: `frontend/src/pages/RequestDetail.tsx` (перевести на общий модуль)

**Interfaces:**
- Consumes: `LimitResult`, `LimitLine` из `api.ts`.
- Produces: `overallTag(overall)`, `overallColor(overall)`, `lineTag(status)`, `lineColor(status)` — используются обеими страницами.

- [ ] **Step 1: Создать `frontend/src/limits-ui.ts`**

```ts
// Перевод кодов автопроверки лимитов в человеческий текст и цвет.
// Раньше эти лестницы были продублированы в RequestNew.tsx и RequestDetail.tsx.
import type { LimitResult } from './api'

type Overall = LimitResult['overall']
type LineStatus = 'ok' | 'exceeded' | 'unknown'

export const OVERALL_TAG: Record<Overall, string> = {
  within: 'В пределах лимитов',
  exceeded: 'Есть превышение лимитов',
  insufficient: 'Не хватает данных для проверки',
  not_checked: 'Лимиты не проверяются',
}

export const overallColor = (o: Overall): string =>
  o === 'within' ? 'green' : o === 'exceeded' ? 'red' : o === 'insufficient' ? 'orange' : 'default'

export const LINE_TAG: Record<LineStatus, string> = {
  ok: 'в норме', exceeded: 'превышение', unknown: 'нет данных',
}

export const lineColor = (s: LineStatus): string =>
  s === 'ok' ? 'green' : s === 'exceeded' ? 'red' : 'orange'
```

- [ ] **Step 2: Перевести обе страницы на общий модуль**

В `RequestNew.tsx` и `RequestDetail.tsx` удалить локальные объекты/функции `OVERALL_TAG`, `overallColor`, `lineTag`, `lineColor` (как бы они там ни назывались) и импортировать их из `../limits-ui`. Запасную ветку `result.overall_title ?? OVERALL_TAG[...]` сохранить как есть — сервер это поле присылает.

- [ ] **Step 3: Разбить форму на три группы**

Ширину карточки поменять с 1180 на 900. Перед группами полей вставить заголовки:

```tsx
        <Typography.Title level={5} style={{ marginTop: 0 }}>Кто едет</Typography.Title>
        {/* ФИО + телефон */}

        <Typography.Title level={5}>Куда и когда</Typography.Title>
        {/* страна, город, даты, цель */}

        <Typography.Title level={5}>Что бронируем и за сколько</Typography.Title>
        {/* состав поездки, плательщик, транспорт, класс, стоимость билетов, проживание */}
```

Баннер про TravelMart сжать до одной строки:

```tsx
      <Alert type="info" showIcon style={{ marginBottom: 16 }}
        message={
          <Space wrap>
            <span>Сначала подберите билеты и отель в TravelMart, затем впишите № командировки сюда.</span>
            <Button size="small" type="primary" onClick={openTravelmart}>Перейти в TravelMart ↗</Button>
          </Space>
        } />
```

- [ ] **Step 4: Гасить поля, ненужные для выбранного состава поездки**

Завести состояние состава и отключать поля:

```tsx
  const [composition, setComposition] = useState<string>('билеты и отель')
  const noTickets = composition === 'только отель'
  const noHotel = composition === 'только билеты'
```

В поле «Состав поездки» добавить `onChange={(v) => setComposition(v)}`. Полям «Транспорт», «Класс билета», «Стоимость билетов, ₽» добавить `disabled={noTickets}`, полю «Стоимость проживания» — `disabled={noHotel}`. Для «Класса билета» условие складывается с прежним: `disabled={noTickets || !transportType || transportType === 'нет'}`.

- [ ] **Step 5: Переоформить окно сверки лимитов**

В модальном окне сверки (открывается перед созданием заявки) итог вынести наверх крупной
цветной строкой, а поле обязательного комментария подсветить, пока оно пустое:

```tsx
        <Alert
          type={preview.overall === 'within' ? 'success'
              : preview.overall === 'exceeded' ? 'error'
              : preview.overall === 'insufficient' ? 'warning' : 'info'}
          showIcon
          style={{ marginBottom: 12 }}
          message={preview.overall_title ?? OVERALL_TAG[preview.overall]}
          description={preview.approver} />
```

Ниже — прежняя таблица строк проверки (`preview.lines`) с тегами через `lineColor`/`LINE_TAG`.
Поле комментария при превышении:

```tsx
        {preview.overall === 'exceeded' && (
          <Form.Item
            validateStatus={overComment.trim() ? undefined : 'error'}
            help={overComment.trim() ? undefined : 'При превышении лимитов комментарий обязателен'}>
            <Input.TextArea rows={3} value={overComment}
              onChange={(e) => setOverComment(e.target.value)}
              placeholder="Почему выбран вариант с превышением..." />
          </Form.Item>
        )}
```

- [ ] **Step 6: Проверить сборку**

Run: `cd C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка проходит.

- [ ] **Step 7: Проверить глазами**

Открыть «Создать заявку»: три заголовка-группы, ширина ~900, пейзажа нет. Выбрать состав «только отель» — поля транспорта серые; «только билеты» — серым становится проживание. Отправить форму: окно сверки лимитов открывается, итог — цветной строкой сверху, при
превышении поле комментария подсвечено красным, пока не заполнено.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/limits-ui.ts frontend/src/pages/RequestNew.tsx frontend/src/pages/RequestDetail.tsx
git commit -m "feat(вид): форма создания заявки — три группы полей, гашение лишних полей, общий модуль лимитов"
```

---

## ЧАСТЬ 4 — справочник, журнал, роль администратора

### Task 7: Роль «Администратор» на сервере

**Files:**
- Modify: `backend/app/models/models.py:12-29` (класс `Role`)
- Modify: `backend/app/services/visibility.py:49-55` (`can_view`), `:37-44` (`in_queue` — без изменений, проверить)
- Create: `backend/set_role.py`
- Create: `backend/test_module15.py`

**Interfaces:**
- Consumes: `Role`, `User`, `Request` из моделей.
- Produces: `Role.ADMIN == "admin"`; `can_view` пропускает админа ко всем заявкам. Задачи 8, 9 и 10 на это опираются.

- [ ] **Step 1: Написать падающий тест**

Создать `backend/test_module15.py`:

```python
# -*- coding: utf-8 -*-
"""Модуль 15: роль администратора, справочник, журнал. Запуск: python test_module15.py"""
import io, sys
from datetime import date, timedelta
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import app.main  # noqa: F401  (миграции + сиды при импорте)
from fastapi import HTTPException
from app.models.db import SessionLocal
from app.models.models import User, Request, Role, Stage
from app.services.visibility import can_view

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

db = SessionLocal()
d1 = date.today() + timedelta(days=5); d2 = d1 + timedelta(days=2)

admin = User(id=801, full_name="Администратор портала", email="admin@medfarmu.ru", role=Role.ADMIN)
staff = User(id=802, full_name="Иванов Иван Иванович", email="ivanov@medfarmu.ru", role=Role.EMPLOYEE)
req = Request(id=8801, employee_name="Кто-то Другой", employee_email="other@medfarmu.ru",
              employee_id=None, destination_city="Казань", destination_country="Россия",
              date_start=d1, date_end=d2, stage=Stage.DIRECTOR_REVIEW)

print("=== Роль администратора ===")
check("роль есть в справочнике ролей", Role.ADMIN in Role.ALL and Role.ADMIN in Role.TITLES)
check("администратор видит чужую заявку", can_view(admin, req, None, None) is True)
check("сотрудник чужую не видит", can_view(staff, req, None, None) is False)

db.close()
print(f"\nИтого: {ok} OK, {fail} FAIL")
sys.exit(1 if fail else 0)
```

- [ ] **Step 2: Убедиться, что тест падает**

Run: `cd C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & '.\.venv\Scripts\python.exe' test_module15.py`
Expected: падение с `AttributeError: type object 'Role' has no attribute 'ADMIN'`.

- [ ] **Step 3: Добавить роль**

В `backend/app/models/models.py` в класс `Role`:

```python
    EMPLOYEE = "employee"              # Обычный сотрудник
    ADMIN = "admin"                    # Администратор портала (журнал по системе; позже — группа AD)

    ALL = [DEPT_HEAD, DIRECTOR, OFFICE_MANAGER, HR, EMPLOYEE, ADMIN]

    TITLES = {
        DEPT_HEAD: "Руководитель отдела",
        DIRECTOR: "Генеральный директор",
        OFFICE_MANAGER: "Офис-менеджер",
        HR: "HR-отдел",
        EMPLOYEE: "Сотрудник",
        ADMIN: "Администратор",
    }
```

- [ ] **Step 4: Дать администратору охват как у HR**

В `backend/app/services/visibility.py` в `can_view` заменить первую проверку:

```python
    # Администратор портала видит всё как HR, но в согласовании не участвует
    # (в STAGE_ROLES его нет, кнопок этапов не получает).
    if user.role in (Role.HR, Role.OFFICE_MANAGER, Role.ADMIN):
        return True
```

Там же поправить строку описания охвата в докстринге модуля: «HR, офис-менеджер, администратор — все заявки».

- [ ] **Step 5: Убедиться, что тест проходит**

Run: `cd C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & '.\.venv\Scripts\python.exe' test_module15.py`
Expected: `Итого: 3 OK, 0 FAIL`.

- [ ] **Step 6: Создать скрипт выдачи роли**

`backend/set_role.py`:

```python
# -*- coding: utf-8 -*-
"""Выдать роль учётной записи вручную (пока не подключён Active Directory).

Запуск:  python set_role.py admin@medfarmu.ru admin
Роли:    dept_head, director, office_manager, hr, employee, admin
"""
import sys

from app.models.db import SessionLocal
from app.models.models import User, Role


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    email, role = sys.argv[1].strip().lower(), sys.argv[2].strip()
    if role not in Role.ALL:
        print(f"Неизвестная роль «{role}». Допустимые: {', '.join(Role.ALL)}")
        return 2
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            print(f"Учётная запись {email} не найдена")
            return 1
        user.role = role
        db.commit()
        print(f"{user.full_name} ({email}) — теперь «{Role.TITLES[role]}»")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 7: Проверить скрипт на несуществующей учётке**

Run: `cd C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & '.\.venv\Scripts\python.exe' set_role.py нет@medfarmu.ru admin`
Expected: «Учётная запись нет@medfarmu.ru не найдена», код возврата 1.

- [ ] **Step 8: Commit**

```bash
git add backend/app/models/models.py backend/app/services/visibility.py backend/set_role.py backend/test_module15.py
git commit -m "feat(модуль 15): роль администратора портала + скрипт выдачи роли до подключения AD"
```

---

### Task 8: Эндпоинт справочника сотрудников

**Files:**
- Create: `backend/app/api/employees.py`
- Modify: `backend/app/main.py` (подключить роутер)
- Modify: `backend/test_module15.py` (дописать проверки)

**Interfaces:**
- Consumes: `Role.ADMIN` из Task 7.
- Produces: `GET /api/employees` → список объектов `{id, full_name, position, department, organization, is_dept_head, dept_head_name, category?, category_title?}`. Поля `category`/`category_title` присутствуют только для ролей director / hr / office_manager / admin. Экран из Task 10 опирается на эти имена.

- [ ] **Step 1: Дописать падающие проверки в `test_module15.py`**

Перед `db.close()` вставить:

```python
print("=== Справочник сотрудников ===")
from app.api.employees import list_employees

rows_admin = list_employees(db=db, user=admin)
rows_staff = list_employees(db=db, user=staff)
check("справочник не пуст", len(rows_admin) > 0, len(rows_admin))
check("администратор видит категорию лимитов", rows_admin[0].get("category") is not None)
check("сотрудник категорию НЕ получает", "category" not in rows_staff[0])
check("сотрудник видит отдел и должность",
      "department" in rows_staff[0] and "position" in rows_staff[0])
check("руководитель отдела подставлен хотя бы кому-то",
      any(r.get("dept_head_name") for r in rows_admin))
```

- [ ] **Step 2: Убедиться, что тест падает**

Run: `cd C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & '.\.venv\Scripts\python.exe' test_module15.py`
Expected: `ModuleNotFoundError: No module named 'app.api.employees'`.

- [ ] **Step 3: Создать `backend/app/api/employees.py`**

```python
"""Справочник сотрудников (модуль 15): список для экрана «Справочник».

Данные уже лежат в таблице employees (загружаются из выгрузок 1С при старте).
Категорию лимитов — фактически «ранг» сотрудника — получают только роли,
которые и так работают с лимитами: директор, HR, офис-менеджер, администратор.
Остальным поле не отправляется вовсе (а не прячется в браузере).
"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import Employee, User, Role

router = APIRouter(prefix="/api/employees", tags=["Справочник"])

# Кому показываем категорию лимитов
CATEGORY_ROLES = (Role.DIRECTOR, Role.HR, Role.OFFICE_MANAGER, Role.ADMIN)


@router.get("")
def list_employees(db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)) -> list[dict]:
    """Весь справочник. Сортировка — по отделу, затем по ФИО."""
    employees = db.scalars(
        select(Employee).where(Employee.is_active == True)).all()  # noqa: E712

    # Руководитель на отдел: собираем один раз в память, чтобы не делать
    # отдельный запрос на каждого из ~89 сотрудников.
    head_by_dept: dict[str, str] = {}
    for e in employees:
        if e.is_dept_head and e.department and e.department not in head_by_dept:
            head_by_dept[e.department] = e.full_name

    show_category = user.role in CATEGORY_ROLES
    rows: list[dict] = []
    for e in sorted(employees, key=lambda x: ((x.department or "яяя"), x.full_name)):
        row = {
            "id": e.id,
            "full_name": e.full_name,
            "position": e.position,
            "department": e.department,
            "organization": e.organization,
            "is_dept_head": e.is_dept_head,
            # У самого руководителя отдела согласует сразу директор — руководителя не пишем
            "dept_head_name": None if e.is_dept_head else head_by_dept.get(e.department or ""),
        }
        if show_category:
            row["category"] = e.category
            row["category_title"] = Employee.CATEGORY_TITLES.get(e.category, e.category)
        rows.append(row)
    return rows
```

- [ ] **Step 4: Подключить роутер**

В `backend/app/main.py` рядом с существующими подключениями:

```python
from app.api import auth, requests as requests_api, files as files_api, employees as employees_api
...
app.include_router(employees_api.router)
```

- [ ] **Step 5: Убедиться, что тест проходит**

Run: `cd C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & '.\.venv\Scripts\python.exe' test_module15.py`
Expected: `Итого: 8 OK, 0 FAIL`.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/employees.py backend/app/main.py backend/test_module15.py
git commit -m "feat(модуль 15): эндпоинт справочника сотрудников, категория лимитов только привилегированным ролям"
```

---

### Task 9: Эндпоинты журнала по системе

**Files:**
- Create: `backend/app/api/admin.py`
- Modify: `backend/app/main.py` (подключить роутер)
- Modify: `backend/test_module15.py` (дописать проверки)

**Interfaces:**
- Consumes: `Role.ADMIN` из Task 7.
- Produces: `GET /api/admin/audit?limit&offset` → `{total, rows:[{id, request_id, user_name, action, details, created_at}]}`; `GET /api/admin/notifications?limit&offset` → `{total, rows:[{id, request_id, to_email, subject, send_status, created_at}]}`. Обоим — 403 для не-администратора. Экран из Task 10 опирается на эти имена.

- [ ] **Step 1: Дописать падающие проверки в `test_module15.py`**

```python
print("=== Журнал по системе ===")
from app.api.admin import system_audit, system_notifications

out = system_audit(limit=5, offset=0, db=db, user=admin)
check("администратор получает журнал действий", isinstance(out.get("rows"), list))
check("в ответе есть общее число", isinstance(out.get("total"), int))
check("ограничение limit соблюдается", len(out["rows"]) <= 5, len(out["rows"]))

out_mail = system_notifications(limit=5, offset=0, db=db, user=admin)
check("администратор получает журнал писем", isinstance(out_mail.get("rows"), list))

for name, fn in (("действий", system_audit), ("писем", system_notifications)):
    try:
        fn(limit=5, offset=0, db=db, user=staff)
        check(f"сотрудник НЕ получает журнал {name}", False, "запрос прошёл!")
    except HTTPException as e:
        check(f"сотрудник НЕ получает журнал {name} (403)", e.status_code == 403, e.detail)
```

- [ ] **Step 2: Убедиться, что тест падает**

Run: `cd C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & '.\.venv\Scripts\python.exe' test_module15.py`
Expected: `ModuleNotFoundError: No module named 'app.api.admin'`.

- [ ] **Step 3: Создать `backend/app/api/admin.py`**

```python
"""Журнал по всей системе (модуль 15) — только для роли «Администратор».

Ограничение не для красоты: общий журнал показывает чужие заявки и адреса,
то есть обходит разграничение видимости из модуля 2. Поэтому доступ к нему
уже, чем «всем участникам согласования».
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.models.db import get_db
from app.models.models import AuditLog, Notification, User, Role

router = APIRouter(prefix="/api/admin", tags=["Администрирование"])


def _require_admin(user: User) -> None:
    if user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Общий журнал доступен только администратору портала.")


@router.get("/audit")
def system_audit(limit: int = 200, offset: int = 0, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)) -> dict:
    """Действия по всей системе, свежие сверху."""
    _require_admin(user)
    limit = max(1, min(limit, 500))
    total = db.scalar(select(func.count(AuditLog.id))) or 0
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc())
                      .limit(limit).offset(max(0, offset))).all()
    return {"total": total, "rows": [
        {"id": r.id, "request_id": r.request_id, "user_name": r.user_name,
         "action": r.action, "details": r.details, "created_at": r.created_at}
        for r in rows]}


@router.get("/notifications")
def system_notifications(limit: int = 200, offset: int = 0, db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)) -> dict:
    """Письма по всей системе, свежие сверху."""
    _require_admin(user)
    limit = max(1, min(limit, 500))
    total = db.scalar(select(func.count(Notification.id))) or 0
    rows = db.scalars(select(Notification).order_by(Notification.id.desc())
                      .limit(limit).offset(max(0, offset))).all()
    return {"total": total, "rows": [
        {"id": r.id, "request_id": r.request_id, "to_email": r.to_email,
         "subject": r.subject, "send_status": r.send_status, "created_at": r.created_at}
        for r in rows]}
```

- [ ] **Step 4: Подключить роутер**

В `backend/app/main.py`:

```python
from app.api import auth, requests as requests_api, files as files_api, employees as employees_api, admin as admin_api
...
app.include_router(admin_api.router)
```

- [ ] **Step 5: Убедиться, что тест проходит**

Run: `cd C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'; & '.\.venv\Scripts\python.exe' test_module15.py`
Expected: `Итого: 14 OK, 0 FAIL`.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/admin.py backend/app/main.py backend/test_module15.py
git commit -m "feat(модуль 15): журнал действий и писем по всей системе — только администратору"
```

---

### Task 10: Экраны «Справочник» и «Журнал»

**Files:**
- Modify: `frontend/src/pages/EmployeesPage.tsx` (заглушка из Task 2 → полноценный экран)
- Modify: `frontend/src/pages/JournalPage.tsx` (то же)

**Interfaces:**
- Consumes: `GET /api/employees` (Task 8), `GET /api/admin/audit` и `GET /api/admin/notifications` (Task 9).
- Produces: ничего для других задач.

- [ ] **Step 1: Написать экран справочника**

`frontend/src/pages/EmployeesPage.tsx`:

```tsx
// Справочник сотрудников (модуль 15). Данные — из выгрузок 1С, лежат в базе портала.
import { useEffect, useMemo, useState } from 'react'
import { Card, Input, Select, Space, Table, Tag, Typography } from 'antd'
import { api } from '../api'

interface EmployeeRow {
  id: number
  full_name: string
  position: string | null
  department: string | null
  organization: string | null
  is_dept_head: boolean
  dept_head_name: string | null
  category?: string
  category_title?: string
}

export default function EmployeesPage() {
  const [rows, setRows] = useState<EmployeeRow[]>([])
  const [loading, setLoading] = useState(true)
  const [dept, setDept] = useState<string | undefined>()
  const [org, setOrg] = useState<string | undefined>()
  const [query, setQuery] = useState('')

  useEffect(() => {
    api.get<EmployeeRow[]>('/employees').then(({ data }) => setRows(data)).finally(() => setLoading(false))
  }, [])

  const departments = useMemo(
    () => Array.from(new Set(rows.map((r) => r.department).filter((d): d is string => !!d))).sort(),
    [rows])

  const filtered = useMemo(() => rows.filter((r) =>
    (!dept || r.department === dept) &&
    (!org || r.organization === org) &&
    (!query.trim() || r.full_name.toLowerCase().includes(query.trim().toLowerCase()))
  ), [rows, dept, org, query])

  // Колонку категории показываем, только если сервер её прислал (право проверено там же)
  const showCategory = rows.some((r) => r.category !== undefined)
  const noHead = filtered.filter((r) => !r.is_dept_head && !r.dept_head_name).length

  const columns = [
    { title: 'ФИО', dataIndex: 'full_name',
      render: (v: string, r: EmployeeRow) => (
        <Space size={6}>{v}{r.is_dept_head && <Tag color="blue">руководитель отдела</Tag>}</Space>) },
    { title: 'Отдел', dataIndex: 'department', width: 200, render: (v: string | null) => v ?? '—' },
    { title: 'Должность', dataIndex: 'position', render: (v: string | null) => v ?? '—' },
    { title: 'Организация', dataIndex: 'organization', width: 110, render: (v: string | null) => v ?? '—' },
    { title: 'Согласует командировку', dataIndex: 'dept_head_name', width: 240,
      render: (v: string | null, r: EmployeeRow) => v
        ? v
        : <Typography.Text type="warning">
            {r.is_dept_head ? 'генеральный директор' : 'руководитель не определён'}
          </Typography.Text> },
    ...(showCategory ? [{ title: 'Категория лимитов', dataIndex: 'category_title', width: 220,
      render: (v: string | undefined) => v ?? '—' }] : []),
  ]

  return (
    <>
      <Typography.Title level={4} className="page-title" style={{ marginTop: 0, marginBottom: 16 }}>
        Справочник сотрудников
      </Typography.Title>
      <Card>
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Space wrap>
            <Select allowClear placeholder="Отдел" style={{ minWidth: 220 }} value={dept}
              onChange={setDept} options={departments.map((d) => ({ value: d }))} />
            <Select allowClear placeholder="Организация" style={{ width: 140 }} value={org}
              onChange={setOrg} options={[{ value: 'МФД' }, { value: 'МФО' }]} />
            <Input.Search allowClear placeholder="Поиск по ФИО" style={{ width: 260 }}
              onChange={(e) => setQuery(e.target.value)} />
            {noHead > 0 && (
              <Typography.Text type="warning">
                Без руководителя отдела: {noHead} — их заявки пойдут сразу генеральному директору
              </Typography.Text>
            )}
          </Space>
          <Table<EmployeeRow> rowKey="id" size="small" loading={loading}
            dataSource={filtered} columns={columns} pagination={{ pageSize: 50 }} />
        </Space>
      </Card>
    </>
  )
}
```

- [ ] **Step 2: Написать экран журнала**

`frontend/src/pages/JournalPage.tsx`:

```tsx
// Журнал действий и писем по всей системе. Виден только администратору:
// сервер отдаёт 403 остальным, пункт меню им тоже не показывается.
import { useEffect, useState } from 'react'
import { Card, Table, Tabs, Typography } from 'antd'
import { Link } from 'react-router-dom'
import dayjs from 'dayjs'
import { api } from '../api'

interface AuditRow {
  id: number; request_id: number | null; user_name: string | null
  action: string; details: string | null; created_at: string
}
interface MailRow {
  id: number; request_id: number | null; to_email: string
  subject: string; send_status: string; created_at: string
}

const PAGE = 200

const requestLink = (id: number | null) =>
  id ? <Link to={`/requests/${id}`}>№{id}</Link> : '—'

const when = (v: string) => dayjs(v).format('DD.MM.YYYY HH:mm')

export default function JournalPage() {
  const [audit, setAudit] = useState<AuditRow[]>([])
  const [mails, setMails] = useState<MailRow[]>([])
  const [totals, setTotals] = useState({ audit: 0, mails: 0 })
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    Promise.all([
      api.get<{ total: number; rows: AuditRow[] }>(`/admin/audit?limit=${PAGE}`),
      api.get<{ total: number; rows: MailRow[] }>(`/admin/notifications?limit=${PAGE}`),
    ]).then(([a, m]) => {
      setAudit(a.data.rows); setMails(m.data.rows)
      setTotals({ audit: a.data.total, mails: m.data.total })
    }).finally(() => setLoading(false))
  }, [])

  const auditColumns = [
    { title: 'Когда', dataIndex: 'created_at', width: 150, render: when },
    { title: 'Кто', dataIndex: 'user_name', width: 220, render: (v: string | null) => v ?? '—' },
    { title: 'Действие', dataIndex: 'action', width: 240 },
    { title: 'Детали', dataIndex: 'details', render: (v: string | null) => v ?? '—' },
    { title: 'Заявка', dataIndex: 'request_id', width: 90, render: requestLink },
  ]

  const mailColumns = [
    { title: 'Когда', dataIndex: 'created_at', width: 150, render: when },
    { title: 'Кому', dataIndex: 'to_email', width: 260 },
    { title: 'Тема', dataIndex: 'subject' },
    { title: 'Статус отправки', dataIndex: 'send_status', width: 260 },
    { title: 'Заявка', dataIndex: 'request_id', width: 90, render: requestLink },
  ]

  return (
    <>
      <Typography.Title level={4} className="page-title" style={{ marginTop: 0, marginBottom: 16 }}>
        Журнал по системе
      </Typography.Title>
      <Card>
        <Tabs items={[
          { key: 'audit', label: `Действия (${totals.audit})`, children: (
            <Table<AuditRow> rowKey="id" size="small" loading={loading} dataSource={audit}
              columns={auditColumns} pagination={{ pageSize: 50 }} />) },
          { key: 'mails', label: `Письма (${totals.mails})`, children: (
            <Table<MailRow> rowKey="id" size="small" loading={loading} dataSource={mails}
              columns={mailColumns} pagination={{ pageSize: 50 }} />) },
        ]} />
      </Card>
      <Typography.Text type="secondary">
        Показаны последние {PAGE} записей каждого вида.
      </Typography.Text>
    </>
  )
}
```

- [ ] **Step 3: Проверить сборку**

Run: `cd C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка проходит.

- [ ] **Step 4: Проверить глазами под двумя ролями**

Выдать себе роль администратора: `cd C:\TravelmartIntegration\backend; & '.\.venv\Scripts\python.exe' set_role.py hr@medfarmu.ru admin` — войти этой учёткой: в меню есть «Журнал», обе вкладки наполнены, ссылки на заявки открываются. Затем вернуть роль: `set_role.py hr@medfarmu.ru hr` — пункт «Журнал» пропал, а прямой заход на `/journal` показывает пустую таблицу (сервер ответил 403).

Под обычным сотрудником открыть «Справочник»: колонки «Категория лимитов» нет.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/EmployeesPage.tsx frontend/src/pages/JournalPage.tsx
git commit -m "feat(модуль 15): экраны справочника сотрудников и журнала по системе"
```

---

### Task 11: Итоговая проверка и документы

**Files:**
- Modify: `docs/Карта функционала (рабочий список).md` (модули 15, 11)
- Modify: `docs/Аудит кода (узкие места).md` (закрытые пункты)
- Modify: `CLAUDE.md` (раздел про правила дизайна)

**Interfaces:**
- Consumes: результат всех предыдущих задач.
- Produces: ничего.

- [ ] **Step 1: Прогнать все серверные тесты**

Run:
```powershell
cd C:\TravelmartIntegration\backend; $env:PYTHONPATH='C:\TravelmartIntegration\backend'
foreach ($t in @('test_module15.py','test_module5.py','test_visibility.py','test_v40.py','test_ticketing.py','test_finalize.py','test_booking_fact.py','test_module3.py','test_validation.py','test_backup.py')) {
  Write-Output "=== $t ==="; & '.\.venv\Scripts\python.exe' $t 2>&1 | Select-String -Pattern 'FAIL|Итого|ИТОГО|Traceback'
}
```
Expected: во всех наборах `FAIL=0`.

- [ ] **Step 2: Собрать интерфейс**

Run: `cd C:\TravelmartIntegration\frontend; npm run build`
Expected: сборка без ошибок.

- [ ] **Step 3: Обновить «Карту функционала»**

Модуль 15 перевести из 🟡 в ✅ с датой 2026-07-29 и перечислением сделанного (деловая тема, боковое меню, плитки, карточка в две колонки, форма по группам, пейзажи удалены). Модуль 11 «Журналы» дополнить: появился общий журнал по системе для роли администратора. Добавить строку про новый модуль «Справочник сотрудников — экран» в разделе C (модуль 13).

- [ ] **Step 4: Обновить документ аудита**

В «Костыли и избыточность» отметить закрытыми: дублирование лестниц лимитов между `RequestNew.tsx` и `RequestDetail.tsx` (вынесено в `limits-ui.ts`). Добавить строку про новый долг: экран журнала грузит последние 200 записей без фильтра по датам — при росте базы понадобится фильтр.

- [ ] **Step 5: Обновить CLAUDE.md**

В разделе про дизайн заменить устаревшие правила прежнего исполнителя (пейзажи, запрет анимаций, тёплый кремовый текст) на актуальные: деловая тема, цвет = смысл, палитра, боковое меню, анимации разрешены (с пометкой про риск на удалённом рабочем столе), `:focus-visible` не убирать. Указать, что фоновых сцен больше нет.

- [ ] **Step 6: Commit**

```bash
git add "docs/Карта функционала (рабочий список).md" "docs/Аудит кода (узкие места).md" CLAUDE.md
git commit -m "docs(вид): карта функционала, аудит и CLAUDE.md приведены в соответствие с новым оформлением"
```

---

## Порядок и точки остановки

После каждой части портал остаётся рабочим — можно остановиться и показать людям:

1. **Часть 1** (задачи 1–3) — новая тема, боковое меню, плитки.
2. **Часть 2** (задачи 4–5) — карточка в две колонки, пейзажи удалены.
3. **Часть 3** (задача 6) — форма создания.
4. **Часть 4** (задачи 7–11) — справочник, журнал, роль администратора, документы.

После каждой части владелец перезапускает портал (`start_server.bat`) — процесс запущен под другой учётной записью Windows, из сессии его не перезапустить.
