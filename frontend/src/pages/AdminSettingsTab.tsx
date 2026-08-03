// Вкладка «Настройки»: то, что администратору можно менять с экрана — без правки
// файла .env и без перезапуска. Остальные выключатели показаны справочно: их
// неверное переключение либо запирает вход всем, либо не подействовало бы до
// перезапуска, а кнопка-обманка хуже её отсутствия.
import { useEffect, useState } from 'react'
import { Alert, App as AntdApp, Button, Input, Space, Switch, Table, Tag, Typography } from 'antd'
import { api, errorText } from '../api'

interface Field {
  key: string
  title: string
  kind: string
  hint: string
  value: string
  from_env: boolean
  env_value: string
  updated_at: string | null
  updated_by: string | null
}

interface ReadonlyFlag {
  key: string
  title: string
  hint: string
  enabled: boolean
}

interface View {
  editable: Field[]
  readonly: ReadonlyFlag[]
}

const TRUE_WORDS = ['1', 'true', 'yes', 'on', 'да', 'вкл']

export default function AdminSettingsTab() {
  const { message } = AntdApp.useApp()
  const [view, setView] = useState<View | null>(null)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setLoading(true)
    api.get<View>('/admin/settings')
      .then(({ data }) => {
        setView(data)
        setDraft(Object.fromEntries(data.editable.map((f) => [f.key, f.value])))
      })
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false))
  }
  useEffect(load, [])

  if (error) return <Alert type="error" showIcon message="Не удалось загрузить настройки" description={error} />

  const changed = (view?.editable ?? []).filter((f) => draft[f.key] !== f.value)

  const save = () => {
    setSaving(true)
    api.put('/admin/settings', { items: changed.map((f) => ({ key: f.key, value: draft[f.key] })) })
      .then(({ data }) => {
        message.success(data.saved ? `Сохранено изменений: ${data.saved}` : 'Изменений не было')
        load()
      })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setSaving(false))
  }

  const reset = (field: Field) => {
    setSaving(true)
    api.put('/admin/settings', { items: [{ key: field.key, value: null }] })
      .then(() => { message.success('Возвращено значение из файла'); load() })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setSaving(false))
  }

  const editor = (f: Field) =>
    f.kind === 'bool' ? (
      <Switch checked={TRUE_WORDS.includes((draft[f.key] ?? '').toLowerCase())}
        onChange={(on) => setDraft({ ...draft, [f.key]: on ? 'true' : 'false' })} />
    ) : (
      <Input style={{ maxWidth: 420 }} value={draft[f.key] ?? ''}
        placeholder={f.kind === 'email_or_empty' ? 'пусто — боевой режим' : undefined}
        onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} />
    )

  const columns = [
    {
      title: 'Настройка', width: 320,
      render: (_: unknown, f: Field) => (
        <Space direction="vertical" size={0}>
          <Typography.Text strong>{f.title}</Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>{f.hint}</Typography.Text>
        </Space>
      ),
    },
    { title: 'Значение', render: (_: unknown, f: Field) => editor(f) },
    {
      title: 'Откуда', width: 220,
      render: (_: unknown, f: Field) => f.from_env
        ? <Typography.Text type="secondary">из файла .env</Typography.Text>
        : (
          <Space direction="vertical" size={0}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              изменено на портале{f.updated_by ? `: ${f.updated_by}` : ''}
            </Typography.Text>
            <Button size="small" type="link" style={{ paddingLeft: 0 }}
              disabled={saving} onClick={() => reset(f)}>
              вернуть значение из файла ({f.env_value || 'пусто'})
            </Button>
          </Space>
        ),
    },
  ]

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Table<Field> rowKey="key" size="small" loading={loading} pagination={false}
        dataSource={view?.editable ?? []} columns={columns} scroll={{ x: 'max-content' }} />
      <Button type="primary" loading={saving} disabled={!changed.length} onClick={save}>
        Сохранить
      </Button>

      <Typography.Title level={5} style={{ marginBottom: 0 }}>
        Меняется только в файле .env
      </Typography.Title>
      <Space direction="vertical" size={4}>
        {(view?.readonly ?? []).map((f) => (
          <Space key={f.key}>
            <Tag color={f.enabled ? 'green' : 'default'}>
              {f.enabled ? 'включено' : 'выключено'}
            </Tag>
            <Typography.Text>{f.title}</Typography.Text>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>{f.hint}</Typography.Text>
          </Space>
        ))}
      </Space>
    </Space>
  )
}
