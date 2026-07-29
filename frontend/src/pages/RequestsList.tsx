// Список заявок: плитки сводки + вкладки по роли + фильтр по отделу и поиск по ФИО
import { useEffect, useMemo, useState, type KeyboardEvent } from 'react'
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
        {r.returned_by_director && r.status === 'В процессе' && <Tag color="orange">возвращена директором</Tag>}
      </>) },
  ]

  const renderTable = (data: RequestItem[]) => (
    // scroll x: на узком экране таблица прокручивается внутри себя, а не распирает страницу
    <Table<RequestItem> rowKey="id" size="small" loading={loading} dataSource={data} columns={columns}
      scroll={{ x: 'max-content' }}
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
            onClick={() => t.tab && setActiveKey(t.tab)}
            {...(t.tab ? {
              role: 'button',
              tabIndex: 0,
              onKeyDown: (e: KeyboardEvent) => {
                if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setActiveKey(t.tab!) }
              },
            } : {})}>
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
