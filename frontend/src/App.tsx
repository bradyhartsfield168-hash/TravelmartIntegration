// Рамка приложения: шапка с пользователем, страницы, защита «только для вошедших».
import { BrowserRouter, Navigate, Outlet, Route, Routes, useNavigate } from 'react-router-dom'
import { Button, Layout, Space, Tag, Typography } from 'antd'
import LoginPage from './pages/LoginPage'
import RequestsList from './pages/RequestsList'
import RequestNew from './pages/RequestNew'
import RequestDetailPage from './pages/RequestDetail'
import type { User } from './api'

function Shell() {
  const navigate = useNavigate()
  const token = localStorage.getItem('token')
  const user: User | null = JSON.parse(localStorage.getItem('user') ?? 'null')

  if (!token) return <Navigate to="/login" replace />

  const logout = () => {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    navigate('/login')
  }

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Layout.Header className="app-header"
        style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <Space size={12} className="brand-wrap" style={{ cursor: 'pointer' }} onClick={() => navigate('/')}>
          <div className="brand-badge"><span>✈</span></div>
          <div style={{ lineHeight: 1.2 }}>
            <Typography.Text strong style={{ fontSize: 16, display: 'block' }}>
              Командировки
            </Typography.Text>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              сервис согласования · МФО
            </Typography.Text>
          </div>
        </Space>
        <Space size={12}>
          {user && (
            <>
              <Typography.Text strong>{user.full_name}</Typography.Text>
              <Tag color="blue" style={{ marginInlineEnd: 0 }}>{user.role_title}</Tag>
            </>
          )}
          <Button size="small" onClick={logout}>Выйти</Button>
        </Space>
      </Layout.Header>
      <Layout.Content style={{ padding: 24, maxWidth: 1280, width: '100%', margin: '0 auto' }}>
        <Outlet />
      </Layout.Content>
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
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
