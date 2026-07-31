// Рамка приложения: узкая шапка, боковое меню, страницы, защита «только для вошедших».
//
// Мобильные устройства: сделан МИНИМУМ — интерфейс не разваливается на узком экране
// (меню прячется в кнопку, страница не едет вбок, таблицы прокручиваются внутри себя).
// Полноценная мобильная версия — отдельная работа, решение владельца 2026-07-29.
import { useEffect, useState } from 'react'
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Button, Drawer, Grid, Layout, Menu, Space, Spin, Tag, Typography } from 'antd'
import { MenuOutlined } from '@ant-design/icons'
import LoginPage from './pages/LoginPage'
import RequestsList from './pages/RequestsList'
import RequestNew from './pages/RequestNew'
import RequestDetailPage from './pages/RequestDetail'
import EmployeesPage from './pages/EmployeesPage'
import JournalPage from './pages/JournalPage'
import { menuItemsFor } from './menu'
import { api } from './api'
import type { User } from './api'

// Возврат с корпоративного портала: сессия (или, при отказе, пометка об ошибке)
// приходит после решётки — не уходит на сервер и не оседает в журналах веб-сервера.
// Разбираем один раз при загрузке модуля, до того как Shell впервые прочитает localStorage.
const hashParams = new URLSearchParams(window.location.hash.slice(1))
const tokenFromPortal = hashParams.get('token')
const handoffError = hashParams.get('handoff_error')
if (tokenFromPortal) {
  localStorage.setItem('token', tokenFromPortal)
  localStorage.removeItem('user') // данные о себе подтянутся запросом /api/auth/me ниже
}
if (handoffError && !localStorage.getItem('token')) {
  // На LoginPage используется как ФЛАГ (сессия — сигнал показать свою фразу), а не как
  // текст из адреса: иначе адрес мог бы стать переносчиком чужого текста на нашу страницу.
  // Ставим только когда человек НЕ в системе: если сессия уже есть, он просто проходит
  // внутрь, а залежавшийся флаг всплыл бы позже — при следующем выходе он увидел бы
  // ошибку перехода, которого не делал.
  sessionStorage.setItem('handoffError', '1')
}
if (tokenFromPortal || handoffError) {
  // replaceState, а не location.hash = '': присваивание hash добавляет НОВУЮ запись
  // в историю поверх старой (та, что с токеном/пометкой в адресе, никуда не девается) —
  // кнопка «Назад» показала бы её снова. replaceState меняет текущую запись на месте,
  // не трогая обычные параметры адреса (pathname/search) — только решётку убирает.
  window.history.replaceState(null, '', window.location.pathname + window.location.search)
}

function Shell() {
  const navigate = useNavigate()
  const location = useLocation()
  const [menuOpen, setMenuOpen] = useState(false)
  // md = 768 точек: ниже этого меню уезжает в выдвижную панель по кнопке
  const wide = Grid.useBreakpoint().md
  const token = localStorage.getItem('token')
  const [user, setUser] = useState<User | null>(() => JSON.parse(localStorage.getItem('user') ?? 'null'))
  const [meFailed, setMeFailed] = useState(false)

  // После перехода с портала в хранилище есть токен, но нет данных о пользователе —
  // дотягиваем их тем же запросом, что использует остальное приложение для проверки сессии.
  useEffect(() => {
    if (token && !user) {
      api.get<User>('/auth/me').then(({ data }) => {
        localStorage.setItem('user', JSON.stringify(data))
        setUser(data)
      }).catch(() => setMeFailed(true)) // 401 — interceptor в api.ts сам отправит на страницу входа
    }
  }, [token, user])

  if (!token) return <Navigate to="/login" replace />
  // Пока не знаем, кто вошёл (сразу после перехода с корпоративного портала данных о
  // себе ещё нет), страницы не рисуем: список заявок выбирает вкладку ОДИН раз, при
  // первой отрисовке, и без роли директор попадал бы в «Мои заявки» вместо «На
  // согласовании у меня». Заодно не мигает плашка «в домене не указана ваша почта».
  // Не дождались ответа (сервер недоступен) — на страницу входа, а не вечный кружок.
  if (!user) return meFailed ? <Navigate to="/login" replace /> : <Spin fullscreen tip="Входим…" />

  const logout = () => {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    navigate('/login')
  }

  // Подсветка пункта меню: карточка заявки и создание относятся к разделу «Заявки»
  const selected = location.pathname.startsWith('/requests') ? '/' : location.pathname

  const menu = (
    <Menu mode="inline" selectedKeys={[selected]} style={{ borderInlineEnd: 'none', paddingTop: 8 }}
          items={menuItemsFor(user?.role).map((m) => ({ key: m.key, label: m.label }))}
          onClick={({ key }) => { navigate(key); setMenuOpen(false) }} />
  )

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Layout.Header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                              gap: 8, borderBottom: '1px solid #e4eaf4', position: 'sticky', top: 0,
                              zIndex: 100, paddingInline: wide ? 20 : 12 }}>
        <Space size={10} style={{ cursor: 'pointer', minWidth: 0 }} onClick={() => navigate('/')}>
          <div className="brand-badge"><span>✈</span></div>
          {wide && <Typography.Text strong style={{ fontSize: 15 }}>Командировки</Typography.Text>}
        </Space>
        <Space size={8} style={{ minWidth: 0 }}>
          {user && (
            <>
              {/* На узком экране имя прячем — иначе шапка не помещается */}
              {wide && <Typography.Text strong>{user.full_name}</Typography.Text>}
              <Tag color="blue" style={{ marginInlineEnd: 0 }}>{user.role_title}</Tag>
            </>
          )}
          <Button size="small" onClick={logout}>Выйти</Button>
          {!wide && <Button size="small" icon={<MenuOutlined />} onClick={() => setMenuOpen(true)}
                            aria-label="Открыть меню" />}
        </Space>
      </Layout.Header>
      <Layout>
        {/* Широкий экран: меню липнет под шапкой (56px) и прокручивается само,
            если пунктов станет больше высоты экрана.
            Узкий экран: меню уезжает в выдвижную панель по кнопке в шапке. */}
        {wide && (
          <Layout.Sider width={220} theme="light"
            style={{ borderRight: '1px solid #e4eaf4', position: 'sticky', top: 56,
                     height: 'calc(100vh - 56px)', overflowY: 'auto' }}>
            {menu}
          </Layout.Sider>
        )}
        <Drawer open={menuOpen} onClose={() => setMenuOpen(false)} placement="left"
                width={240} styles={{ body: { padding: 0 } }} title="Меню">
          {menu}
        </Drawer>
        {/* minWidth: 0 обязателен: без него широкая таблица распирает страницу вбок */}
        <Layout.Content style={{ padding: wide ? 20 : 12, maxWidth: 1440, width: '100%', minWidth: 0 }}>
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
