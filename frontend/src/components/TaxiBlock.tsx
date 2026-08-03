// Блок «Такси» в карточке заявки. Портал не заказывает машину — он только открывает
// сотруднику корпоративную оплату; заказ тот делает в приложении Яндекс Go.
import { useState } from 'react'
import { Alert, App as AntdApp, Button, Card, Input, Modal, Space, Table, Tag, Typography } from 'antd'
import { api, errorText } from '../api'

interface Ride {
  order_id: string
  started_at: string | null
  source: string
  destination: string
  tariff: string
  status: string
  cost: number | null
}

interface Props {
  requestId: number
  status?: string
  error?: string | null
  rides?: Ride[] | null
  canConnect: boolean          // сам командируемый или администратор, и поездка не прошла
  onChanged: () => void
}

const money = (v: number | null) =>
  v === null ? '—' : v.toLocaleString('ru-RU', { minimumFractionDigits: 2 }) + ' ₽'

export default function TaxiBlock({ requestId, status, error, rides, canConnect, onChanged }: Props) {
  const { message } = AntdApp.useApp()
  const [asking, setAsking] = useState(false)
  const [phone, setPhone] = useState('')
  const [busy, setBusy] = useState(false)

  const connect = () => {
    setBusy(true)
    api.post(`/requests/${requestId}/taxi/connect`, phone ? { phone } : {})
      .then(() => { message.success('Запрос отправлен'); setAsking(false); onChanged() })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setBusy(false))
  }

  const total = (rides || []).reduce((sum, r) => sum + (r.cost || 0), 0)

  return (
    <Card title="Такси" size="small">
      <Space direction="vertical" size={10} style={{ width: '100%' }}>
        {status === 'подключено' && (
          <Alert type="success" showIcon message="Корпоративное такси подключено"
            description="Закажите машину в приложении Яндекс Go, выбрав способ оплаты «Корпоративный счёт»." />
        )}
        {status === 'ошибка' && (
          <Alert type="error" showIcon message="Такси подключить не удалось" description={error}
            action={canConnect && <Button size="small" onClick={() => setAsking(true)}>Повторить</Button>} />
        )}
        {(!status || status === 'не требуется') && (
          <Space>
            <Typography.Text type="secondary">Корпоративное такси не запрашивалось.</Typography.Text>
            {canConnect && <Button size="small" onClick={() => setAsking(true)}>Подключить такси</Button>}
          </Space>
        )}

        {!!(rides && rides.length) && (
          <>
            <Table<Ride> rowKey="order_id" size="small" pagination={false} dataSource={rides}
              scroll={{ x: 'max-content' }}
              columns={[
                { title: 'Дата', dataIndex: 'started_at', width: 150,
                  render: (v: string | null) => v ? new Date(v).toLocaleString('ru-RU') : '—' },
                { title: 'Откуда', dataIndex: 'source' },
                { title: 'Куда', dataIndex: 'destination' },
                { title: 'Класс', dataIndex: 'tariff', width: 110 },
                { title: 'Стоимость', dataIndex: 'cost', width: 130,
                  render: (v: number | null) => v === null ? <Tag>в пути</Tag> : money(v) },
              ]} />
            <Typography.Text strong>Итого по завершённым поездкам: {money(total)}</Typography.Text>
          </>
        )}
      </Space>

      <Modal open={asking} title="Подключить корпоративное такси" okText="Подключить"
        cancelText="Отмена" confirmLoading={busy} onOk={connect} onCancel={() => setAsking(false)}>
        <Space direction="vertical" style={{ width: '100%' }}>
          <Typography.Text>
            Укажите номер телефона, на котором установлен Яндекс Go — на него подключится
            корпоративная оплата на даты командировки.
          </Typography.Text>
          <Input placeholder="+7 900 000-00-00" value={phone}
            onChange={(e) => setPhone(e.target.value)} />
        </Space>
      </Modal>
    </Card>
  )
}
