// Одна таблица журнала: действия ИЛИ письма — что просили свойством kind.
// Прежняя страница JournalPage.tsx показывала обе через собственные вкладки;
// теперь вкладки задаёт раздел «Администрирование», а здесь остаётся одна таблица.
import { useEffect, useState } from 'react'
import { Alert, Grid, Table, Typography } from 'antd'
import { Link } from 'react-router-dom'
import dayjs from 'dayjs'
import { api, errorText } from '../api'

interface AuditRow {
  id: number; request_id: number | null; user_name: string | null
  action: string; details: string | null; created_at: string
}
interface MailRow {
  id: number; request_id: number | null; to_email: string
  subject: string; send_status: string; created_at: string
}
type Row = AuditRow & Partial<MailRow>

const PAGE = 200

const requestLink = (id: number | null) =>
  id ? <Link to={`/requests/${id}`}>№{id}</Link> : '—'

const when = (v: string) => dayjs(v).format('DD.MM.YYYY HH:mm')

const auditColumns = [
  { title: 'Когда', dataIndex: 'created_at', width: 150, render: when },
  { title: 'Кто', dataIndex: 'user_name', width: 220, render: (v: string | null) => v ?? '—' },
  { title: 'Действие', dataIndex: 'action', width: 240 },
  { title: 'Детали', dataIndex: 'details', render: (v: string | null) => v ?? '—' },
  { title: 'Заявка', dataIndex: 'request_id', width: 90, render: requestLink },
]

const mailColumns = [
  { title: 'Когда', dataIndex: 'created_at', width: 150, render: when },
  { title: 'Кому', dataIndex: 'to_email', width: 260 },
  { title: 'Тема', dataIndex: 'subject' },
  { title: 'Статус отправки', dataIndex: 'send_status', width: 260 },
  { title: 'Заявка', dataIndex: 'request_id', width: 90, render: requestLink },
]

export default function JournalTab({ kind }: { kind: 'audit' | 'mails' }) {
  const wide = Grid.useBreakpoint().md
  const [rows, setRows] = useState<Row[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    const path = kind === 'audit' ? 'audit' : 'notifications'
    api.get<{ total: number; rows: Row[] }>(`/admin/${path}?limit=${PAGE}`)
      .then(({ data }) => { setRows(data.rows); setTotal(data.total) })
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false))
  }, [kind])

  if (error) return <Alert type="error" showIcon message="Не удалось загрузить журнал" description={error} />

  return (
    <>
      <Table<Row> rowKey="id" size="small" loading={loading} dataSource={rows}
        scroll={wide ? undefined : { x: 'max-content' }}
        columns={kind === 'audit' ? auditColumns : mailColumns}
        pagination={{ pageSize: 50 }} />
      <Typography.Text type="secondary">
        Показаны последние {PAGE} записей из {total}.
      </Typography.Text>
    </>
  )
}
