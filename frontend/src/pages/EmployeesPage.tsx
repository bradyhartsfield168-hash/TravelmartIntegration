// Справочник сотрудников (модуль 15). Данные — из выгрузок 1С, лежат в базе портала.
import { useEffect, useMemo, useState } from 'react'
import { Alert, Card, Grid, Input, Select, Space, Table, Tag, Typography } from 'antd'
import { api, errorText } from '../api'

interface EmployeeRow {
  id: number
  full_name: string
  position: string | null
  department: string | null
  organization: string | null
  is_dept_head: boolean
  approver: string
  category?: string
  category_title?: string
}

export default function EmployeesPage() {
  const wide = Grid.useBreakpoint().md
  const [rows, setRows] = useState<EmployeeRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [dept, setDept] = useState<string | undefined>()
  const [org, setOrg] = useState<string | undefined>()
  const [query, setQuery] = useState('')

  useEffect(() => {
    api.get<EmployeeRow[]>('/employees').then(({ data }) => setRows(data))
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false))
  }, [])

  const departments = useMemo(
    () => Array.from(new Set(rows.map((r) => r.department).filter((d): d is string => !!d))).sort(),
    [rows])

  const filtered = useMemo(() => rows.filter((r) =>
    (!dept || r.department === dept) &&
    (!org || r.organization === org) &&
    (!query.trim() || r.full_name.toLowerCase().includes(query.trim().toLowerCase()))
  ), [rows, dept, org, query])

  // Колонку категории показываем, только если сервер её прислал (право проверено там же)
  const showCategory = rows.some((r) => r.category !== undefined)
  const noHead = filtered.filter((r) => r.approver === 'руководитель не определён').length

  const columns = [
    { title: 'ФИО', dataIndex: 'full_name',
      render: (v: string, r: EmployeeRow) => (
        <Space size={6}>{v}{r.is_dept_head && <Tag color="blue">руководитель отдела</Tag>}</Space>) },
    { title: 'Отдел', dataIndex: 'department', width: 200, render: (v: string | null) => v ?? '—' },
    { title: 'Должность', dataIndex: 'position', render: (v: string | null) => v ?? '—' },
    { title: 'Организация', dataIndex: 'organization', width: 110, render: (v: string | null) => v ?? '—' },
    { title: 'Согласует командировку', dataIndex: 'approver', width: 240,
      render: (v: string) => v === 'руководитель не определён'
        ? <Typography.Text type="warning">{v}</Typography.Text>
        : v },
    ...(showCategory ? [{ title: 'Категория лимитов', dataIndex: 'category_title', width: 220,
      render: (v: string | undefined) => v ?? '—' }] : []),
  ]

  return (
    <>
      <Typography.Title level={4} className="page-title" style={{ marginTop: 0, marginBottom: 16 }}>
        Справочник сотрудников
      </Typography.Title>
      {error ? (
        <Alert type="error" showIcon message="Не удалось загрузить справочник" description={error} />
      ) : (
        <Card>
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Space wrap>
              <Select allowClear placeholder="Отдел" style={{ minWidth: 220 }} value={dept}
                onChange={setDept} options={departments.map((d) => ({ value: d }))} />
              <Select allowClear placeholder="Организация" style={{ width: 140 }} value={org}
                onChange={setOrg} options={[{ value: 'МФД' }, { value: 'МФО' }]} />
              <Input.Search allowClear placeholder="Поиск по ФИО" style={{ width: 260 }}
                onChange={(e) => setQuery(e.target.value)} />
              {noHead > 0 && (
                <Typography.Text type="warning">
                  Без руководителя отдела: {noHead} — их заявки пойдут сразу генеральному директору
                </Typography.Text>
              )}
            </Space>
            <Table<EmployeeRow> rowKey="id" size="small" loading={loading}
              scroll={wide ? undefined : { x: 'max-content' }}
              dataSource={filtered} columns={columns} pagination={{ pageSize: 50 }} />
          </Space>
        </Card>
      )}
    </>
  )
}
