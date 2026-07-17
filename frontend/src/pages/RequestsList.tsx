// Список заявок: таблица со статусами
import { useEffect, useState } from 'react'
import { Button, Card, Table, Tag, Typography } from 'antd'
import { Link, useNavigate } from 'react-router-dom'
import dayjs from 'dayjs'
import { api, type RequestItem, type User } from '../api'
import { SceneDawnOcean } from '../scenes'

const statusColor: Record<string, string> = {
  'В процессе': 'blue',
  'Завершено': 'green',
  'Согласование невозможно': 'red',
}

export default function RequestsList() {
  const [rows, setRows] = useState<RequestItem[]>([])
  const [loading, setLoading] = useState(true)
  const navigate = useNavigate()
  // Сотрудник заявки в программе не создаёт (они приходят с сайта) — кнопку не показываем
  const me: User | null = JSON.parse(localStorage.getItem('user') ?? 'null')
  const canCreate = me?.role !== 'employee'

  useEffect(() => {
    api.get<RequestItem[]>('/requests').then(({ data }) => setRows(data)).finally(() => setLoading(false))
  }, [])

  return (
    <>
      {/* Фон главной: рассвет над океаном, остров офисных небоскрёбов — новый день */}
      <div className="scene-bg" aria-hidden>
        <SceneDawnOcean />
      </div>
      <div className="scene-fg scene-dark">
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 16 }}>
        <Typography.Title level={3} className="page-title" style={{ margin: 0 }}>Заявки на командировки</Typography.Title>
        {canCreate && <Button type="primary" onClick={() => navigate('/requests/new')}>Создать заявку</Button>}
      </div>
      <Card styles={{ body: { padding: 0 } }}>
      <Table<RequestItem>
        rowKey="id"
        loading={loading}
        dataSource={rows}
        onRow={(r) => ({ onClick: () => navigate(`/requests/${r.id}`), style: { cursor: 'pointer' } })}
        columns={[
          { title: '№', dataIndex: 'id', width: 60 },
          { title: '№ на сайте', dataIndex: 'external_id', width: 110, render: (v) => v ?? '—' },
          { title: 'Сотрудник', dataIndex: 'employee_name', render: (v, r) => <Link to={`/requests/${r.id}`}>{v}</Link> },
          { title: 'Куда', render: (_, r) => `${r.destination_country}, ${r.destination_city}` },
          {
            title: 'Даты', render: (_, r) =>
              `${dayjs(r.date_start).format('DD.MM.YYYY')} — ${dayjs(r.date_end).format('DD.MM.YYYY')}`,
          },
          { title: 'За счёт средств', dataIndex: 'payer', width: 130, render: (v) => v ?? '—' },
          { title: 'Этап', dataIndex: 'stage_title' },
          {
            title: 'Статус', dataIndex: 'status', width: 220,
            render: (v: string, r) => (
              <>
                <Tag color={statusColor[v]}>{v}</Tag>
                {r.returned_by_director && r.status === 'В процессе' && (
                  <Tag color="orange">возвращена директором</Tag>
                )}
              </>
            ),
          },
        ]}
      />
      </Card>
      </div>
    </>
  )
}
