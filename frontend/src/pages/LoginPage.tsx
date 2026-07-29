// Страница входа. Регистрации нет: учётные записи заводятся централизованно
// (в будущем — через Active Directory).
import { useState } from 'react'
import { App as AntdApp, Button, Card, Form, Input, Typography } from 'antd'
import { useNavigate } from 'react-router-dom'
import { api, errorText } from '../api'

export default function LoginPage() {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(false)
  const { message } = AntdApp.useApp() // уведомления через тему — чёткие, без анимаций

  const finish = async (values: { email?: string; password?: string }) => {
    setLoading(true)
    try {
      // Пробелы по краям почты — не ошибка: аккуратно убираем перед отправкой
      const { data } = await api.post('/auth/login', {
        email: values.email?.trim(),
        password: values.password,
      })
      localStorage.setItem('token', data.access_token)
      localStorage.setItem('user', JSON.stringify(data.user))
      message.success(`Здравствуйте, ${data.user.full_name}!`)
      navigate('/')
    } catch (e) {
      message.error(errorText(e))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-bg">
      <Card className="login-card">
        <div style={{ textAlign: 'center', marginBottom: 24 }}>
          <div className="brand-badge" style={{ width: 44, height: 44, fontSize: 22, margin: '0 auto' }}><span>✈</span></div>
          <Typography.Title level={4} style={{ margin: 0 }}>Командировки</Typography.Title>
          <Typography.Text type="secondary">корпоративный сервис согласования</Typography.Text>
        </div>
        <Form layout="vertical" onFinish={finish}>
          <Form.Item name="email" label="Доменный логин или рабочая почта"
            rules={[{ required: true, message: 'Укажите логин или почту',
              transform: (v) => String(v ?? '').trim() }]}>
            <Input placeholder="ivanov.i или name@medfarmu.ru" />
          </Form.Item>
          <Form.Item name="password" label="Пароль" rules={[{ required: true, message: 'Укажите пароль' }]}>
            <Input.Password />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={loading}>Войти</Button>
        </Form>
        <Typography.Paragraph type="secondary" style={{ marginTop: 16, marginBottom: 0, fontSize: 12 }}>
          Учётные записи выдаются администратором. Если у вас нет доступа —
          обратитесь в административный отдел.
        </Typography.Paragraph>
      </Card>
    </div>
  )
}
