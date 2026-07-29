// Журнал действий и писем по всей системе. Виден только администратору:
// сервер отдаёт 403 остальным, пункт меню им тоже не показывается.
import { useEffect, useState } from 'react'
import { Alert, Card, Grid, Table, Tabs, Typography } from 'antd'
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

const PAGE = 200

const requestLink = (id: number | null) =>
  id ? <Link to={`/requests/${id}`}>№{id}</Link> : '—'

const when = (v: string) => dayjs(v).format('DD.MM.YYYY HH:mm')

export default function JournalPage() {
  const wide = Grid.useBreakpoint().md
  const [audit, setAudit] = useState<AuditRow[]>([])
  const [mails, setMails] = useState<MailRow[]>([])
  const [totals, setTotals] = useState({ audit: 0, mails: 0 })
  const [loading, setLoading] = useState(true)
  const [forbidden, setForbidden] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([
      api.get<{ total: number; rows: AuditRow[] }>(`/admin/audit?limit=${PAGE}`),
      api.get<{ total: number; rows: MailRow[] }>(`/admin/notifications?limit=${PAGE}`),
    ]).then(([a, m]) => {
      setAudit(a.data.rows); setMails(m.data.rows)
      setTotals({ audit: a.data.total, mails: m.data.total })
    }).catch((e) => {
      if (e.response?.status === 403) setForbidden(true)
      else setError(errorText(e))
    }).finally(() => setLoading(false))
  }, [])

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

  return (
    <>
      <Typography.Title level={4} className="page-title" style={{ marginTop: 0, marginBottom: 16 }}>
        Журнал по системе
      </Typography.Title>
      {forbidden ? (
        <Alert type="warning" showIcon
          message="Журнал доступен только администратору портала"
          description="У вашей учётной записи нет прав на просмотр журнала действий и писем." />
      ) : error ? (
        <Alert type="error" showIcon message="Не удалось загрузить журнал" description={error} />
      ) : (
        <>
          <Card>
            <Tabs items={[
              { key: 'audit', label: `Действия (${totals.audit})`, children: (
                <Table<AuditRow> rowKey="id" size="small" loading={loading} dataSource={audit}
                  scroll={wide ? undefined : { x: 'max-content' }}
                  columns={auditColumns} pagination={{ pageSize: 50 }} />) },
              { key: 'mails', label: `Письма (${totals.mails})`, children: (
                <Table<MailRow> rowKey="id" size="small" loading={loading} dataSource={mails}
                  scroll={wide ? undefined : { x: 'max-content' }}
                  columns={mailColumns} pagination={{ pageSize: 50 }} />) },
            ]} />
          </Card>
          <Typography.Text type="secondary">
            Показаны последние {PAGE} записей каждого вида.
          </Typography.Text>
        </>
      )}
    </>
  )
}
