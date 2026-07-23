// Список заявок: вкладки по роли + фильтр по отделу и поиск по ФИО (модуль 2)
import { useEffect, useMemo, useState } from 'react'
import { Button, Card, Input, Select, Space, Table, Tabs, Tag, Typography } from 'antd'
import { Link, useNavigate } from 'react-router-dom'
import dayjs from 'dayjs'
import { api, type RequestItem, type User } from '../api'
import { SceneDawnOcean } from '../scenes'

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
  const canCreate = true  // модуль 3: создают все роли (сотрудник — за себя)
  const hasQueue = role === 'dept_head' || role === 'director'
  const hasAll = role === 'dept_head' || role === 'hr' || role === 'office_manager'
  const allTabLabel = role === 'dept_head' ? 'Заявки отдела' : 'Все заявки'

  useEffect(() => {
    api.get<RequestItem[]>('/requests').then(({ data }) => setRows(data)).finally(() => setLoading(false))
  }, [])

  // Список отделов для фильтра (из полученных заявок)
  const departments = useMemo(
    () => Array.from(new Set(rows.map((r) => r.department).filter((d): d is string => !!d))).sort(),
    [rows])

  // Заявки для вкладки «Все/Заявки отдела» с учётом фильтра и поиска
  const allFiltered = useMemo(() => rows.filter((r) =>
    (!dept || r.department === dept) &&
    (!query.trim() || r.employee_name.toLowerCase().includes(query.trim().toLowerCase()))
  ), [rows, dept, query])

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
        {r.returned_by_director && r.status === 'В процессе' && <Tag color="orange">возвращена директором</Tag>}
      </>) },
  ]

  const renderTable = (data: RequestItem[]) => (
    <Table<RequestItem> rowKey="id" loading={loading} dataSource={data} columns={columns}
      onRow={(r) => ({ onClick: () => navigate(`/requests/${r.id}`), style: { cursor: 'pointer' } })} />
  )

  const defaultTab = hasQueue ? 'queue' : hasAll ? 'all' : 'mine'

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
      <div className="scene-bg" aria-hidden><SceneDawnOcean /></div>
      <div className="scene-fg scene-dark">
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 16 }}>
          <Typography.Title level={3} className="page-title" style={{ margin: 0 }}>
            Заявки на командировки</Typography.Title>
          {canCreate && <Button type="primary" onClick={() => navigate('/requests/new')}>Создать заявку</Button>}
        </div>
        <Card styles={{ body: { padding: tabs.length > 1 ? 16 : 0 } }}>
          {tabs.length > 1 ? <Tabs defaultActiveKey={defaultTab} items={tabs} /> : renderTable(rows.filter((r) => r.is_mine))}
        </Card>
      </div>
    </>
  )
}
