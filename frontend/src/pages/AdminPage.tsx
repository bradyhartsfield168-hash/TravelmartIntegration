// Раздел «Администрирование»: состояние системы, учётные записи, безопасные настройки
// и журналы. Виден только администратору — сервер отдаёт 403 остальным, пункт меню
// им тоже не показывается.
// Выбранная вкладка живёт в адресе (?tab=users) — чтобы можно было прислать ссылку
// сразу на нужную и чтобы обновление страницы не сбрасывало вкладку.
import { Card, Tabs, Typography } from 'antd'
import { useSearchParams } from 'react-router-dom'
import JournalTab from './JournalTab'
import AdminUsersTab from './AdminUsersTab'
import AdminSettingsTab from './AdminSettingsTab'
import AdminHealthTab from './AdminHealthTab'

const TABS = ['health', 'users', 'settings', 'audit', 'mails']

export default function AdminPage() {
  const [params, setParams] = useSearchParams()
  const raw = params.get('tab') ?? ''
  const tab = TABS.includes(raw) ? raw : 'health'

  return (
    <>
      <Typography.Title level={4} className="page-title" style={{ marginTop: 0, marginBottom: 16 }}>
        Администрирование
      </Typography.Title>
      <Card>
        <Tabs activeKey={tab} destroyInactiveTabPane
          onChange={(key) => setParams(key === 'health' ? {} : { tab: key })}
          items={[
            { key: 'health', label: 'Состояние', children: <AdminHealthTab /> },
            { key: 'users', label: 'Люди', children: <AdminUsersTab /> },
            { key: 'settings', label: 'Настройки', children: <AdminSettingsTab /> },
            { key: 'audit', label: 'Действия', children: <JournalTab kind="audit" /> },
            { key: 'mails', label: 'Письма', children: <JournalTab kind="mails" /> },
          ]} />
      </Card>
    </>
  )
}
