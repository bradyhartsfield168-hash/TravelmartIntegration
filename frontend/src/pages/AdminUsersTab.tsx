// Вкладка «Люди»: учётные записи портала. Одно действие — сменить роль.
// Заводить людей и трогать пароли здесь нельзя намеренно: вход уезжает в домен,
// и эти кнопки прожили бы месяц.
import { useEffect, useState } from 'react'
import { Alert, App as AntdApp, Select, Space, Table, Tag, Typography } from 'antd'
import dayjs from 'dayjs'
import { api, errorText } from '../api'

interface Row {
  id: number
  full_name: string
  email: string
  role: string
  role_title: string
  is_active: boolean
  last_login_at: string | null
  in_directory: boolean
}

interface View {
  roles: { value: string; label: string }[]
  rows: Row[]
}

export default function AdminUsersTab() {
  const { message } = AntdApp.useApp()
  const [view, setView] = useState<View | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setLoading(true)
    api.get<View>('/admin/users')
      .then(({ data }) => setView(data))
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false))
  }
  useEffect(load, [])

  const changeRole = (row: Row, role: string) => {
    setSaving(row.id)
    api.put(`/admin/users/${row.id}/role`, { role })
      .then(({ data }) => {
        message.success(data.changed ? `Роль изменена: ${row.full_name}` : 'Роль не изменилась')
        load()
      })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setSaving(null))
  }

  if (error) return <Alert type="error" showIcon message="Не удалось загрузить учётные записи" description={error} />

  const columns = [
    { title: 'ФИО', dataIndex: 'full_name', width: 260 },
    { title: 'Почта', dataIndex: 'email', width: 260 },
    {
      title: 'Роль', width: 220,
      render: (_: unknown, r: Row) => (
        <Select style={{ width: 200 }} value={r.role} loading={saving === r.id}
          options={view?.roles ?? []} onChange={(v) => changeRole(r, v)} />
      ),
    },
    {
      title: 'Последний вход', dataIndex: 'last_login_at', width: 170,
      render: (v: string | null) =>
        v ? dayjs(v).format('DD.MM.YYYY HH:mm')
          : <Typography.Text type="secondary">не входил</Typography.Text>,
    },
    {
      title: 'Карточка в справочнике 1С', width: 200,
      render: (_: unknown, r: Row) => r.in_directory
        ? <Tag color="green">есть</Tag>
        : <Tag color="orange">нет</Tag>,
    },
  ]

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Table<Row> rowKey="id" size="small" loading={loading} dataSource={view?.rows ?? []}
        columns={columns} pagination={false} scroll={{ x: 'max-content' }} />
      <Typography.Text type="secondary">
        Без карточки в справочнике 1С портал не знает отдела человека и его категории
        лимитов — такой сотрудник не сможет ни согласовать заявку, ни получить проверку
        лимитов. Когда включат вход через домен, роль будет пересчитываться при каждом
        входе из ДВУХ источников: из группы в домене и из справочника 1С (если там
        человек отмечен руководителем отдела — это сработает, даже если группы в домене
        у него вообще нет). «Администратора» вход никогда не понизит. Роль, назначенная
        вручную (например, «Директор» или «Офис-менеджер»), останется как есть, только
        пока ни один из этих двух источников не говорит про человека ничего конкретнее
        «Сотрудника» — стоит хотя бы одному из них выдать одну из ролей портала (сегодня
        по настройке — HR, руководитель отдела или администратор), вручную назначенная
        роль будет молча переписана.
      </Typography.Text>
    </Space>
  )
}
