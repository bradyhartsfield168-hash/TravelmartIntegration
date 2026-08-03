// Вкладка «Лимиты»: нормы командировочных расходов. Править может тот, кому сервер
// разрешил (поле editable) — у остальных поля неактивны и кнопки «Сохранить» нет.
import { useEffect, useState } from 'react'
import { Alert, App as AntdApp, Button, InputNumber, Select, Space, Table, Typography } from 'antd'
import { api, errorText } from '../api'

interface Rule {
  category: string
  category_title: string
  checked: boolean
  air_max: string | null
  rail_max: string | null
  hotel_msk: number | null
  hotel_region: number | null
  spb_rail: number | null
  taxi_classes: string | null
}

interface LimitsView {
  editable: boolean
  per_diem: number
  updated_at: string | null
  updated_by: string | null
  air_classes: string[]
  rail_classes: string[]
  taxi_classes_all: { code: string; title: string }[]
  rules: Rule[]
}

export default function LimitsTab() {
  const { message } = AntdApp.useApp()
  const [view, setView] = useState<LimitsView | null>(null)
  const [rules, setRules] = useState<Rule[]>([])
  const [perDiem, setPerDiem] = useState<number>(0)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setLoading(true)
    api.get<LimitsView>('/limits')
      .then(({ data }) => { setView(data); setRules(data.rules); setPerDiem(data.per_diem) })
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false))
  }
  useEffect(load, [])

  if (error) return <Alert type="error" showIcon message="Не удалось загрузить лимиты" description={error} />
  if (!view) return <Table rowKey="category" loading size="small" dataSource={[]} columns={[]} />

  const editable = view.editable
  const changed = perDiem !== view.per_diem || JSON.stringify(rules) !== JSON.stringify(view.rules)

  const set = (category: string, field: keyof Rule, value: unknown) =>
    setRules((rows) => rows.map((r) => (r.category === category ? { ...r, [field]: value } : r)))

  const save = () => {
    setSaving(true)
    api.put('/limits', {
      per_diem: perDiem,
      rules: rules.filter((r) => r.checked).map((r) => ({
        category: r.category, air_max: r.air_max, rail_max: r.rail_max,
        hotel_msk: r.hotel_msk, hotel_region: r.hotel_region, spb_rail: r.spb_rail,
        taxi_classes: r.taxi_classes || '',
      })),
    })
      .then(({ data }) => {
        message.success(data.saved ? `Сохранено изменений: ${data.saved}` : 'Изменений не было')
        load()
      })
      .catch((e) => message.error(errorText(e)))
      .finally(() => setSaving(false))
  }

  const money = (r: Rule, field: 'hotel_msk' | 'hotel_region' | 'spb_rail') =>
    !r.checked ? <Typography.Text type="secondary">—</Typography.Text> : (
      <InputNumber min={0} max={1000000} step={100} disabled={!editable}
        style={{ width: 130 }} value={r[field]}
        placeholder={field === 'spb_rail' ? 'не проверяется' : undefined}
        onChange={(v) => set(r.category, field, v)} />
    )

  const classCell = (r: Rule, field: 'air_max' | 'rail_max', options: string[]) =>
    !r.checked ? <Typography.Text type="secondary">по факту</Typography.Text> : (
      <Select style={{ width: 130 }} disabled={!editable} value={r[field]}
        options={options.map((c) => ({ value: c, label: c }))}
        onChange={(v) => set(r.category, field, v)} />
    )

  const columns = [
    { title: 'Категория', dataIndex: 'category_title', width: 240,
      render: (v: string, r: Rule) => r.checked ? v
        : <Typography.Text type="secondary">{v} — не проверяется</Typography.Text> },
    { title: 'Класс авиабилета', width: 160,
      render: (_: unknown, r: Rule) => classCell(r, 'air_max', view.air_classes) },
    { title: 'Класс ж/д', width: 160,
      render: (_: unknown, r: Rule) => classCell(r, 'rail_max', view.rail_classes) },
    { title: 'Проживание Москва, ₽/сутки', width: 170,
      render: (_: unknown, r: Rule) => money(r, 'hotel_msk') },
    { title: 'Проживание регионы, ₽/сутки', width: 170,
      render: (_: unknown, r: Rule) => money(r, 'hotel_region') },
    { title: 'Потолок ж/д Москва↔Петербург, ₽', width: 190,
      render: (_: unknown, r: Rule) => money(r, 'spb_rail') },
    { title: 'Класс такси', width: 230,
      render: (_: unknown, r: Rule) => !r.checked
        ? <Typography.Text type="secondary">без ограничения</Typography.Text>
        : (
          <Select mode="multiple" style={{ minWidth: 210 }} disabled={!editable}
            placeholder="без ограничения"
            value={(r.taxi_classes || '').split(',').filter(Boolean)}
            options={view.taxi_classes_all.map((c) => ({ value: c.code, label: c.title }))}
            onChange={(v: string[]) => set(r.category, 'taxi_classes', v.join(','))} />
        ) },
  ]

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      {!editable && (
        <Alert type="info" showIcon message="Только просмотр"
          description="Менять лимиты может генеральный директор, администратор портала или сотрудник, которому это право выдано отдельно." />
      )}
      <Space>
        <Typography.Text>Суточные по РФ, ₽:</Typography.Text>
        <InputNumber min={0} max={100000} step={50} disabled={!editable}
          value={perDiem} onChange={(v) => setPerDiem(v ?? 0)} />
      </Space>
      <Table<Rule> rowKey="category" size="small" loading={loading} dataSource={rules}
        columns={columns} pagination={false} scroll={{ x: 'max-content' }} />
      <Typography.Text type="secondary">
        Пустой потолок ж/д Москва↔Петербург означает «не проверяется».
        Новые значения применяются к новым заявкам; в уже поданных проверка не пересчитывается.
      </Typography.Text>
      {view.updated_at && (
        <Typography.Text type="secondary">
          Последнее изменение: {view.updated_by ?? '—'}, {new Date(view.updated_at).toLocaleString('ru-RU')}
        </Typography.Text>
      )}
      {editable && (
        <Button type="primary" loading={saving} disabled={!changed} onClick={save}>
          Сохранить
        </Button>
      )}
    </Space>
  )
}
