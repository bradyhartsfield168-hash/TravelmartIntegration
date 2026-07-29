// Список заявок: плитки сводки + вкладки по роли + фильтр по отделу и поиск по ФИО
import { useEffect, useMemo, useState, type KeyboardEvent } from 'react'
import { Button, Card, Grid, Input, Select, Space, Table, Tabs, Tag, Typography } from 'antd'
import { Link, useNavigate } from 'react-router-dom'
import dayjs from 'dayjs'
import { api, type RequestItem, type User } from '../api'
import { summaryTiles, rowsForTab } from '../summary'

const statusColor: Record<string, string> = {
  'В процессе': 'blue', 'Завершено': 'green', 'Согласование невозможно': 'red',
}

// Короткие названия этапов для списка: полные («Согласование руководителем отдела»)
// не помещаются в таблицу. В карточке заявки остаются полные.
const SHORT_STAGE: Record<string, string> = {
  dept_head_review: 'Руководитель отдела',
  director_review: 'Ген. директор',
  office_manager: 'Оформление билетов',
  sbis_signing: 'Подписание в СБИС',
  closed: 'Закрыто',
  rejected: 'Отклонено',
}

/** «08.08 — 10.08.2026»: год пишем один раз, если поездка внутри одного года. */
const tripDates = (start: string, end: string) => {
  const a = dayjs(start); const b = dayjs(end)
  return a.year() === b.year()
    ? `${a.format('DD.MM')} — ${b.format('DD.MM.YYYY')}`
    : `${a.format('DD.MM.YYYY')} — ${b.format('DD.MM.YYYY')}`
}

export default function RequestsList() {
  const [rows, setRows] = useState<RequestItem[]>([])
  const [loading, setLoading] = useState(true)
  const [dept, setDept] = useState<string | undefined>()
  const [query, setQuery] = useState('')
  const navigate = useNavigate()
  const wide = Grid.useBreakpoint().md
  const me: User | null = JSON.parse(localStorage.getItem('user') ?? 'null')
  const role = me?.role
  const hasQueue = role === 'dept_head' || role === 'director'
  const hasAll = role === 'dept_head' || role === 'hr' || role === 'office_manager' || role === 'admin'
  const allTabLabel = role === 'dept_head' ? 'Заявки отдела' : 'Все заявки'
  const [activeKey, setActiveKey] = useState(hasQueue ? 'queue' : hasAll ? 'all' : 'mine')
  // Выбранная плитка = отбор заявок в таблице. null — отбора нет.
  const [activeTile, setActiveTile] = useState<string | null>(null)

  useEffect(() => {
    api.get<RequestItem[]>('/requests').then(({ data }) => setRows(data)).finally(() => setLoading(false))
  }, [])

  const departments = useMemo(
    () => Array.from(new Set(rows.map((r) => r.department).filter((d): d is string => !!d))).sort(),
    [rows])

  const tiles = useMemo(() => summaryTiles(rows, role), [rows, role])
  const picked = tiles.find((t) => t.key === activeTile) ?? null

  /** Что показать во вкладке: её заявки + отбор выбранной плиткой (если она про эту вкладку). */
  const tabRows = (tab: string) => {
    const base = rowsForTab(rows, tab)
    return picked && picked.tab === tab ? base.filter(picked.match) : base
  }

  // Вкладка «Все»: сверх отбора плиткой действуют фильтр по отделу и поиск по ФИО
  const allFiltered = useMemo(() => tabRows('all').filter((r) =>
    (!dept || r.department === dept) &&
    (!query.trim() || r.employee_name.toLowerCase().includes(query.trim().toLowerCase()))
  ), [rows, dept, query, activeTile])

  /** Клик по плитке: выбрать отбор, повторный клик по той же — снять. */
  const pickTile = (t: (typeof tiles)[number]) => {
    setActiveKey(t.tab)
    setActiveTile((cur) => (cur === t.key ? null : t.key))
  }

  // Колонки подрезаны, чтобы таблица помещалась в окно без горизонтальной прокрутки:
  // длинные значения обрезаются многоточием (ellipsis) и показываются целиком по наведению.
  const columns = [
    { title: '№', dataIndex: 'id', width: 56 },
    { title: '№ на сайте', dataIndex: 'external_id', width: 92, render: (v: string | null) => v ?? '—' },
    { title: 'Сотрудник', dataIndex: 'employee_name', ellipsis: true,
      render: (v: string, r: RequestItem) => <Link to={`/requests/${r.id}`}>{v}</Link> },
    { title: 'Отдел', dataIndex: 'department', width: 150, ellipsis: true,
      render: (v: string | null) => v ?? '—' },
    // Страну показываем только для заграницы — «Россия» в каждой строке съедала место
    { title: 'Куда', width: 150, ellipsis: true,
      render: (_: unknown, r: RequestItem) =>
        r.destination_country && r.destination_country !== 'Россия'
          ? `${r.destination_country}, ${r.destination_city}` : r.destination_city },
    { title: 'Даты', width: 150,
      render: (_: unknown, r: RequestItem) => tripDates(r.date_start, r.date_end) },
    { title: 'Этап', dataIndex: 'stage', width: 170, ellipsis: true,
      render: (v: string, r: RequestItem) => SHORT_STAGE[v] ?? r.stage_title },
    // «Согласование невозможно» в узкую колонку не влезает — в списке пишем коротко,
    // полное название статуса остаётся в карточке заявки.
    { title: 'Статус', dataIndex: 'status', width: 150,
      render: (v: string, r: RequestItem) => (<>
        <Tag color={statusColor[v]} style={{ marginInlineEnd: 0 }} title={v}>
          {v === 'Согласование невозможно' ? 'Невозможно' : v}</Tag>
        {r.returned_by_director && r.status === 'В процессе' &&
          <Tag color="orange" style={{ marginInlineStart: 4, marginInlineEnd: 0 }}>возврат</Tag>}
      </>) },
  ]

  const renderTable = (data: RequestItem[]) => (
    // На широком экране таблица помещается целиком; прокрутка внутри себя включается
    // только на узком, чтобы не распирать страницу вбок.
    <Table<RequestItem> rowKey="id" size="small" loading={loading} dataSource={data} columns={columns}
      scroll={wide ? undefined : { x: 'max-content' }}
      onRow={(r) => ({ onClick: () => navigate(`/requests/${r.id}`), style: { cursor: 'pointer' } })} />
  )

  const tabs = [
    { key: 'mine', label: 'Мои заявки', children: renderTable(tabRows('mine')) },
    ...(hasQueue ? [{ key: 'queue', label: 'На согласовании у меня',
        children: renderTable(tabRows('queue')) }] : []),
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
        {me && me.email.includes('@')
          ? <Button type="primary" onClick={() => navigate('/requests/new')}>Создать заявку</Button>
          : <Typography.Text type="warning">
              В домене не указана ваша рабочая почта — создавать заявки нельзя. Обратитесь в IT.
            </Typography.Text>}
      </div>

      <Space size={12} style={{ display: 'flex', marginBottom: 12 }} wrap>
        {tiles.map((t) => (
          <div key={t.key} role="button" tabIndex={0}
            className={`tile tile-clickable${activeTile === t.key ? ' tile-active' : ''}`}
            title={activeTile === t.key ? 'Нажмите ещё раз, чтобы показать все' : `Показать только: ${t.label}`}
            onClick={() => pickTile(t)}
            onKeyDown={(e: KeyboardEvent) => {
              if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pickTile(t) }
            }}>
            <div className="tile-value" style={{ color: t.tone === 'warn' && t.value > 0 ? 'var(--warn)' : undefined }}>
              {t.value}</div>
            <div className="tile-label">{t.label}</div>
          </div>
        ))}
      </Space>

      {/* Видимая отметка, что список отобран плиткой, и способ вернуть все заявки */}
      {picked && (
        <div style={{ marginBottom: 12 }}>
          <Tag closable color="blue" onClose={() => setActiveTile(null)}>
            Показаны только: {picked.label}
          </Tag>
        </div>
      )}

      <Card styles={{ body: { padding: tabs.length > 1 ? 16 : 0 } }}>
        {tabs.length > 1
          ? <Tabs activeKey={activeKey} items={tabs}
              onChange={(k) => {
                setActiveKey(k)
                // Отбор плиткой относится к своей вкладке — при уходе на другую снимаем
                setActiveTile((cur) => (tiles.find((t) => t.key === cur)?.tab === k ? cur : null))
              }} />
          : renderTable(tabRows('mine'))}
      </Card>
    </>
  )
}
