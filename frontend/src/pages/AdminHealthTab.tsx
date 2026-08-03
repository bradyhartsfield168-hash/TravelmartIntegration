// Вкладка «Состояние»: одним взглядом видно, что включено и что происходит.
// Всё считается по своей базе — при открытии экран никуда наружу не ходит.
// Живая проверка 1С вынесена на кнопку: иначе страница висела бы вместе с чужим сервером.
import { useEffect, useState } from 'react'
import { Alert, App as AntdApp, Button, Card, Col, Row, Space, Statistic, Tag, Typography } from 'antd'
import { api, errorText } from '../api'

interface Integration { key: string; title: string; enabled: boolean; target: string }

interface Health {
  email: { enabled: boolean; test_redirect: string; last_day_total: number; last_day_failed: number }
  integrations: Integration[]
  backup: { enabled: boolean; age_hours: number | null; interval_hours: number }
  stages: { stage: string; title: string; count: number }[]
}

const onOff = (on: boolean) =>
  <Tag color={on ? 'green' : 'default'}>{on ? 'включено' : 'выключено'}</Tag>

export default function AdminHealthTab() {
  const { message } = AntdApp.useApp()
  const [data, setData] = useState<Health | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)

  useEffect(() => {
    api.get<Health>('/admin/health')
      .then(({ data }) => setData(data))
      .catch((e) => setError(errorText(e)))
  }, [])

  const check1c = () => {
    setChecking(true)
    api.post<{ ok: boolean; detail: string }>('/admin/check-1c')
      .then(({ data }) => (data.ok ? message.success(data.detail) : message.warning(data.detail)))
      .catch((e) => message.error(errorText(e)))
      .finally(() => setChecking(false))
  }

  if (error) return <Alert type="error" showIcon message="Не удалось получить состояние" description={error} />
  if (!data) return <Card loading />

  const backupText = data.backup.age_hours === null
    ? 'копий ещё нет'
    : `${data.backup.age_hours} ч назад`

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Row gutter={[16, 16]}>
        <Col xs={24} md={12} xl={8}>
          <Card size="small" title="Рассылка писем">
            <Space direction="vertical" size={4} style={{ width: '100%' }}>
              {onOff(data.email.enabled)}
              <Statistic title="Писем за сутки" value={data.email.last_day_total} />
              <Typography.Text type={data.email.last_day_failed ? 'danger' : 'secondary'}>
                Не доставлено за сутки: {data.email.last_day_failed}
              </Typography.Text>
              {data.email.test_redirect && (
                <Alert type="warning" showIcon
                  message={`Тестовый режим: всё уходит на ${data.email.test_redirect}`} />
              )}
            </Space>
          </Card>
        </Col>

        <Col xs={24} md={12} xl={8}>
          <Card size="small" title="Резервные копии">
            <Space direction="vertical" size={4}>
              {onOff(data.backup.enabled)}
              <Typography.Text>Последняя копия: {backupText}</Typography.Text>
              <Typography.Text type="secondary">
                Копия делается раз в {data.backup.interval_hours} ч.
              </Typography.Text>
            </Space>
          </Card>
        </Col>

        <Col xs={24} md={12} xl={8}>
          <Card size="small" title="Внешние системы">
            <Space direction="vertical" size={6} style={{ width: '100%' }}>
              {data.integrations.map((i) => (
                <Space key={i.key} wrap>
                  {onOff(i.enabled)}
                  <Typography.Text>{i.title}</Typography.Text>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>{i.target}</Typography.Text>
                </Space>
              ))}
              <Button size="small" loading={checking} onClick={check1c}>
                Проверить связь с 1С
              </Button>
            </Space>
          </Card>
        </Col>
      </Row>

      <Card size="small" title="Заявки по этапам">
        <Row gutter={[16, 16]}>
          {data.stages.map((s) => (
            <Col key={s.stage} xs={12} md={6}>
              <Statistic title={s.title} value={s.count} />
            </Col>
          ))}
        </Row>
      </Card>
    </Space>
  )
}
