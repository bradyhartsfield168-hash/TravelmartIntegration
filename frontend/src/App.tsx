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
        {/* Меню остаётся на месте при прокрутке страницы: липнет под шапкой (56px)
            и прокручивается само, если пунктов станет больше высоты экрана. */}
        <Layout.Sider width={220} theme="light"
          style={{ borderRight: '1px solid #e4eaf4', position: 'sticky', top: 56,
                   height: 'calc(100vh - 56px)', overflowY: 'auto' }}>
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
