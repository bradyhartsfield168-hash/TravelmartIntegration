// Карточка заявки: данные, ход согласования, кнопки текущего этапа, журнал писем и действий.
import { useCallback, useEffect, useState } from 'react'
import {
  Alert, App as AntdApp, Button, Card, DatePicker, Descriptions, Input, InputNumber, Modal, Space, Steps, Table, Tabs, Tag, Typography, Upload,
} from 'antd'
import { UploadOutlined, FileExcelOutlined, FilePdfOutlined, DownloadOutlined } from '@ant-design/icons'
import { useNavigate, useParams } from 'react-router-dom'
import dayjs from 'dayjs'
import {
  api, addFactComment, errorText, type AvailableAction, type LimitLine, type LimitResult, type RequestDetail, type User,
} from '../api'
import { OVERALL_TAG, overallColor, LINE_TAG, lineColor } from '../limits-ui'
import { PROVIDER } from '../provider'
import TaxiBlock from '../components/TaxiBlock'

const statusColor: Record<string, string> = {
  'В процессе': 'blue',
  'Завершено': 'green',
  'Согласование невозможно': 'red',
}

// Этапы рассылки и получатели по умолчанию (можно менять на каждой заявке — по ТЗ)
const NOTIFY_ROLES: { key: string; title: string; def: string }[] = [
  { key: 'dept_head', title: 'Руководитель отдела', def: 'по отделу сотрудника (из справочника)' },
  { key: 'director', title: 'Генеральный директор', def: 'nikolay.bordey@medfarmu.ru' },
  // Офис-менеджеру писем больше не шлём: оформление автоматическое (30.07.2026).
  { key: 'hr', title: 'HR-отдел', def: 'hr@medfarmu.ru' },
  { key: 'accounting', title: 'Бухгалтерия (финальная отбивка)', def: 'co.buh@medfarmu.ru' },
  { key: 'employee', title: 'Командируемый сотрудник', def: 'почта из заявки' },
]

// Название и адрес поставщика — в src/provider.ts, одно место на весь интерфейс.

// Кнопки с «положительным» действием — синие, отказы — красные
const dangerActions = new Set(['reject', 'return'])

// Итог автопроверки лимитов (тег по overall + таблица lines) — переиспользуется
// и для плановых, и для фактических данных, чтобы не заводить второй такой же блок.
function LimitResultView({ lr }: { lr: LimitResult }) {
  return (
    <Space direction="vertical" size={10} style={{ width: '100%' }}>
      <Space wrap>
        <Tag color={overallColor(lr.overall)} style={{ fontSize: 14 }}>
          {lr.overall_title ?? OVERALL_TAG[lr.overall]}
        </Tag>
        <Typography.Text type="secondary">Категория: {lr.category_title}</Typography.Text>
      </Space>
      <Table<LimitLine> rowKey="item" dataSource={lr.lines} size="small" pagination={false}
        columns={[
          { title: 'Показатель', dataIndex: 'item' },
          { title: 'В заявке', dataIndex: 'value', width: 150 },
          { title: 'Лимит', dataIndex: 'limit', width: 160 },
          {
            title: 'Итог', dataIndex: 'status', width: 130,
            render: (s: LimitLine['status']) => (
              <Tag color={lineColor(s)}>{LINE_TAG[s]}</Tag>
            ),
          },
        ]} />
    </Space>
  )
}

interface AuditRow { id: number; user_name: string | null; action: string; details: string | null; created_at: string }
interface MailRow { id: number; to_email: string; subject: string; send_status: string; created_at: string }
interface FileRow { id: number; file_type: string; title: string; original_name: string; created_at: string }

export default function RequestDetailPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { message } = AntdApp.useApp() // уведомления через тему — чёткие, без анимаций
  // Кто вошёл: от роли зависит, что показывать (Фаза 5 — права доступа)
  const me: User | null = JSON.parse(localStorage.getItem('user') ?? 'null')
  const isEmployee = me?.role === 'employee'
  // Оформление портал делает сам сразу после согласия директора (офис-менеджер выведен из
  // процесса 30.07.2026). Заявка задерживается на этапе оформления только когда автоматика
  // не справилась — достраивают её вручную директор или администратор (см. api/files.py).
  const canFinalize = me?.role === 'director' || me?.role === 'admin' || me?.role === 'office_manager'
  // Любой, кто видит заявку, может открыть этап согласования кликом по нему (окно с деталями)
  const [stageView, setStageView] = useState<number | null>(null)
  const [req, setReq] = useState<RequestDetail | null>(null)
  const [actions, setActions] = useState<AvailableAction[]>([])
  const [audit, setAudit] = useState<AuditRow[]>([])
  const [mails, setMails] = useState<MailRow[]>([])
  const [modal, setModal] = useState<AvailableAction | null>(null)
  const [comment, setComment] = useState('')
  const [saving, setSaving] = useState(false)
  // Документы (список на просмотр — загружает их теперь адаптер финализации)
  const [files, setFiles] = useState<FileRow[]>([])
  // Форма финализации оформления (офис-менеджер, этап office_manager)
  const [finDates, setFinDates] = useState<[dayjs.Dayjs, dayjs.Dayjs] | null>(null)
  const [finCity, setFinCity] = useState<string | null>(null)
  const [finTripNumber, setFinTripNumber] = useState('')
  const [finCost, setFinCost] = useState<number | null>(null)
  const [finTicket1, setFinTicket1] = useState<File | null>(null)
  const [finTicket2, setFinTicket2] = useState<File | null>(null)
  const [finBusy, setFinBusy] = useState(false)
  // Получатели писем (изменяемые по ТЗ)
  const [notifyOpen, setNotifyOpen] = useState(false)
  const [notifyValues, setNotifyValues] = useState<Record<string, string>>({})
  const [notifySaving, setNotifySaving] = useState(false)
  // Пояснение сотрудника по превышению лимитов на фактической брони
  const [factComment, setFactComment] = useState('')
  const [factSaving, setFactSaving] = useState(false)
  // Переход к поставщику с предзаполненным маршрутом (кнопка в шапке карточки)
  const [linkLoading, setLinkLoading] = useState(false)

  const load = useCallback(async () => {
    const [r, a] = await Promise.all([
      api.get<RequestDetail>(`/requests/${id}`),
      api.get<{ actions: AvailableAction[] }>(`/requests/${id}/available-actions`),
    ])
    setReq(r.data)
    setActions(a.data.actions)
    // Журналы и файлы — только участникам согласования (сотруднику сервер их не отдаёт)
    if (!isEmployee) {
      const [au, m, f] = await Promise.all([
        api.get<AuditRow[]>(`/requests/${id}/audit`),
        api.get<MailRow[]>(`/requests/${id}/notifications`),
        api.get<FileRow[]>(`/requests/${id}/files`),
      ])
      setAudit(au.data)
      setMails(m.data)
      setFiles(f.data)
    }
  }, [id, isEmployee])

  useEffect(() => { load().catch((e) => message.error(errorText(e))) }, [load])

  if (!req) return null

  const doAction = async () => {
    if (!modal) return
    if (modal.comment_required && !comment.trim()) {
      message.warning('При отказе комментарий обязателен — укажите причину.')
      return
    }
    setSaving(true)
    try {
      // expected_stage — защита от двойных нажатий: сервер проверит, что этап не сменился
      await api.post(`/requests/${req.id}/action`, {
        action: modal.action, comment: comment.trim() || null, expected_stage: req.stage,
      })
      message.success('Действие выполнено')
      setModal(null)
      setComment('')
      await load()
    } catch (e) {
      message.error(errorText(e))
      await load() // обновим карточку — вдруг этап сменился
    } finally {
      setSaving(false)
    }
  }

  // Переход к поставщику: маршрут и даты уже подставлены (номер заявки — это OuterId,
  // существует только после сохранения, поэтому кнопка живёт в карточке, а не на форме).
  const canOpenProvider = (req.is_mine || req.is_creator) && req.status === 'В процессе'

  const openProvider = async () => {
    setLinkLoading(true)
    try {
      const { data } = await api.post<{ url: string }>(`/requests/${req.id}/provider-link`)
      window.open(data.url, '_blank', 'noopener')
    } catch (e) {
      // Интеграция ещё не подключена (503) — показываем обычную ссылку поставщика, если она есть
      if (PROVIDER.url) window.open(PROVIDER.url, '_blank', 'noopener')
      else message.info(errorText(e))
    } finally {
      setLinkLoading(false)
    }
  }

  // --- Ручная достройка оформления (запасной путь, когда автоматика не справилась):
  // даты, город, № командировки, стоимость, PDF-билеты → адаптер соберёт «Титул»,
  // разошлёт письма и создаст командировку в 1С ---
  const officeStage = req.stage === 'office_manager' && canFinalize

  const doFinalize = async () => {
    const [dep, arr] = finDates ?? [dayjs(req.date_start), dayjs(req.date_end)]
    setFinBusy(true)
    try {
      const form = new FormData()
      form.append('date_departure', dep.format('YYYY-MM-DD'))
      form.append('date_arrival', arr.format('YYYY-MM-DD'))
      form.append('destination_city', finCity ?? req.destination_city)
      form.append('passenger', '')
      form.append('trip_number', finTripNumber)
      form.append('transport_cost', finCost != null ? String(finCost) : '')
      if (finTicket1) form.append('tickets', finTicket1)
      if (finTicket2) form.append('tickets', finTicket2)
      await api.post(`/requests/${req.id}/finalize`, form)
      message.success('Командировка оформлена и передана в СБИС')
      await load()
    } catch (e) {
      message.error(errorText(e))
    } finally {
      setFinBusy(false)
    }
  }

  const downloadFile = async (f: FileRow) => {
    try {
      const resp = await api.get(`/requests/${req.id}/files/${f.id}/download`, { responseType: 'blob' })
      const url = URL.createObjectURL(resp.data as Blob)
      const a = document.createElement('a')
      a.href = url
      a.download = f.file_type.startsWith('pdf') ? `${f.title}.pdf` : f.original_name
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      message.error(errorText(e))
    }
  }

  // --- Получатели писем: открыть окно, сохранить изменения ---
  const openNotify = () => {
    const current: Record<string, string> = {}
    for (const r of NOTIFY_ROLES) {
      current[r.key] = (req.notify_overrides?.[r.key] ?? []).join(', ')
    }
    setNotifyValues(current)
    setNotifyOpen(true)
  }

  const saveNotify = async () => {
    setNotifySaving(true)
    try {
      const payload: Record<string, string[]> = {}
      for (const [key, val] of Object.entries(notifyValues)) {
        const emails = val.split(/[,;\s]+/).map((s) => s.trim()).filter(Boolean)
        if (emails.length) payload[key] = emails
      }
      await api.put(`/requests/${req.id}/notify-emails`, payload)
      message.success('Получатели писем сохранены')
      setNotifyOpen(false)
      await load()
    } catch (e) {
      message.error(errorText(e))
    } finally {
      setNotifySaving(false)
    }
  }

  // --- Фактические данные брони: строки «план → факт» и пояснение по превышению ---
  const fmtMoney = (v: number | null | undefined, suffix = '₽') =>
    v != null ? `${v.toLocaleString('ru-RU')} ${suffix}` : '—'
  const factData = req.booking_fact?.fact
  const factRows: { item: string; plan: string; fact: string }[] = []
  if (factData) {
    if (factData.transport_cost != null) {
      factRows.push({ item: 'Стоимость билетов', plan: fmtMoney(req.transport_cost), fact: fmtMoney(factData.transport_cost) })
    }
    if (factData.accommodation_cost != null) {
      factRows.push({ item: 'Проживание', plan: fmtMoney(req.accommodation_cost, '₽/сутки'), fact: fmtMoney(factData.accommodation_cost, '₽/сутки') })
    }
    if (factData.transport_class) {
      factRows.push({ item: 'Класс билета', plan: req.transport_class ?? '—', fact: factData.transport_class })
    }
    if (factData.destination_city) {
      factRows.push({ item: 'Город назначения', plan: req.destination_city ?? '—', fact: factData.destination_city })
    }
  }
  // Пояснение вправе дать: сам командируемый, его руководитель отдела или директор
  const canExplainFact = req.is_mine || me?.role === 'dept_head' || me?.role === 'director'

  const doFactComment = async () => {
    if (!factComment.trim()) {
      message.warning('Пояснение не может быть пустым — укажите причину превышения.')
      return
    }
    setFactSaving(true)
    try {
      await addFactComment(req.id, factComment.trim())
      message.success('Пояснение отправлено')
      setFactComment('')
      await load()
    } catch (e) {
      message.error(errorText(e))
    } finally {
      setFactSaving(false)
    }
  }

  // Ход согласования → шаги для отображения
  const stepStatus = (state: string): 'wait' | 'process' | 'finish' | 'error' => {
    if (state.startsWith('текущий')) return 'process'
    if (state === 'ожидается') return 'wait'
    if (state === 'отказано' || state === 'возвращено директором') return 'error'
    return 'finish'
  }
  const currentIdx = req.timeline.findIndex((s) => s.state.startsWith('текущий'))

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Space>
        <Button onClick={() => navigate('/')}>← К списку</Button>
      </Space>

      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
        <Typography.Title level={4} className="page-title" style={{ margin: 0 }}>
          Заявка №{req.id}{req.external_id ? ` (на сайте №${req.external_id})` : ''} — {req.employee_name}
        </Typography.Title>
        <Tag color={statusColor[req.status]}>{req.status}</Tag>
        <div style={{ marginLeft: 'auto' }}>
          <Space wrap>
            {!isEmployee && <Button onClick={openNotify}>Получатели писем</Button>}
            {canOpenProvider && (
              <Button onClick={openProvider} loading={linkLoading}>
                Перейти к поставщику ({PROVIDER.name}) ↗
              </Button>
            )}
            {req.stage === 'office_manager' && PROVIDER.url && (
              <Button href={PROVIDER.url} target="_blank" rel="noopener noreferrer">
                Перейти в {PROVIDER.name} ↗
              </Button>
            )}
            {actions.map((a) => (
              <Button key={a.action} type="primary" danger={dangerActions.has(a.action)}
                onClick={() => { setModal(a); setComment('') }}>
                {a.title}
              </Button>
            ))}
          </Space>
        </div>
      </div>

      {req.returned_by_director && req.status === 'В процессе' && (
        <Alert type="warning" showIcon message="Заявка возвращена генеральным директором руководителю отдела"
          description="Причина — в комментарии директора (см. «Ход согласования»). Руководитель отдела может доработать заявку и согласовать повторно либо отказать." />
      )}

      {isEmployee && req.status === 'В процессе' && (
        <Alert type="info" showIcon message="Ожидайте результатов согласования"
          description="Ваша заявка проходит согласование. Ниже виден текущий этап; о результате вы получите письмо." />
      )}

      {req.stage === 'sbis_signing' && (
        <Alert type="success" showIcon
          message="Командировка проверена и передана в СБИС на подписание"
          description="Документ «Командировка» создан в 1С:ЗУП и автоматически появился в СБИС. Осталось подписать его в СБИС — это финальный шаг процесса." />
      )}

      <div style={{ display: 'flex', gap: 16, alignItems: 'flex-start', flexWrap: 'wrap' }}>
        <div style={{ flex: '2 1 560px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Card title="Данные заявки">
            <Descriptions column={2} size="small" colon={false}>
              <Descriptions.Item label="Сотрудник">{req.employee_name}</Descriptions.Item>
              <Descriptions.Item label="Почта / телефон">
                {req.employee_email ?? '—'} / {req.employee_phone ?? '—'}
              </Descriptions.Item>
              <Descriptions.Item label="Куда">{req.destination_country}, {req.destination_city}</Descriptions.Item>
              <Descriptions.Item label="Даты">
                {dayjs(req.date_start).format('DD.MM.YYYY')} — {dayjs(req.date_end).format('DD.MM.YYYY')}
              </Descriptions.Item>
              <Descriptions.Item label="Цель поездки">{req.purpose ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Состав поездки">{req.trip_composition ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Транспорт">
                {req.transport_type ?? '—'}{req.transport_class ? `, ${req.transport_class}` : ''}
                {req.transport_cost ? ` — ${req.transport_cost.toLocaleString('ru-RU')} ₽` : ''}
              </Descriptions.Item>
              <Descriptions.Item label="Проживание">
                {req.accommodation_cost ? `${req.accommodation_cost.toLocaleString('ru-RU')} ₽/сутки` : '—'}
              </Descriptions.Item>
              <Descriptions.Item label="Бюджет">{req.budget ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Юридическое лицо">{req.payer ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Руководитель отдела (согласует)" span={2}>
                {req.dept_head_name ?? 'не определён — заявку согласует сразу генеральный директор'}
              </Descriptions.Item>
              <Descriptions.Item label="Маршрут и услуги" span={2}>{req.route_info ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Создана">{dayjs(req.created_at).format('DD.MM.YYYY HH:mm')}</Descriptions.Item>
              <Descriptions.Item label="Обновлена">{dayjs(req.updated_at).format('DD.MM.YYYY HH:mm')}</Descriptions.Item>
            </Descriptions>
          </Card>

          {req.limit_result && (
            <Card title="Проверка лимитов">
              <Space direction="vertical" size={10} style={{ width: '100%' }}>
                {req.over_limit_comment && (
                  <Alert type="warning" showIcon message="Комментарий сотрудника к превышению"
                    description={`«${req.over_limit_comment}»`} />
                )}
                <LimitResultView lr={req.limit_result} />
              </Space>
            </Card>
          )}

          {req.booking_fact && (
            <Card title="Фактические данные брони">
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                <Typography.Text type="secondary">
                  Получено: {dayjs(req.booking_fact.received_at).format('DD.MM.YYYY HH:mm')}
                </Typography.Text>
                {factRows.length > 0 && (
                  <Table rowKey="item" dataSource={factRows} size="small" pagination={false}
                    columns={[
                      { title: 'Показатель', dataIndex: 'item' },
                      { title: 'План', dataIndex: 'plan', width: 200 },
                      { title: 'Факт', dataIndex: 'fact', width: 200 },
                    ]} />
                )}
                <Typography.Text strong>Пересчёт лимитов по фактическим данным</Typography.Text>
                <LimitResultView lr={req.booking_fact.limit_result} />
                {req.fact_over_limit_comment && (
                  <Typography.Text>Пояснение по превышению: «{req.fact_over_limit_comment}»</Typography.Text>
                )}
                {req.needs_fact_explanation && (
                  <Alert type="warning" showIcon
                    message="Заявка остановлена: требуется пояснение сотрудника, почему превышены лимиты" />
                )}
                {req.needs_fact_explanation && canExplainFact && (
                  <Space direction="vertical" size={8} style={{ width: '100%' }}>
                    <Input.TextArea rows={3} value={factComment}
                      onChange={(e) => setFactComment(e.target.value)}
                      placeholder="Поясните причину превышения..." />
                    <Button type="primary" loading={factSaving} onClick={doFactComment}>
                      Отправить пояснение
                    </Button>
                  </Space>
                )}
              </Space>
            </Card>
          )}

          {officeStage && (
            <Card title="Оформление командировки">
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                <Alert type="warning" showIcon
                  message="Заявка не оформилась автоматически"
                  description={'Обычно портал оформляет командировку сам сразу после согласования '
                    + 'директора. Здесь автоматика не справилась — причина в письме, которое ушло '
                    + 'директору. Заполните форму ниже вручную, чтобы достроить заявку.'} />
                <Typography.Text>
                  Введите данные оформления и приложите PDF-билеты. После нажатия кнопки портал
                  сформирует «Титул», отправит билеты сотруднику, письмо в бухгалтерию
                  и создаст командировку в 1С:ЗУП — заявка перейдёт в статус «На подписании в СБИС».
                </Typography.Text>
                <Space wrap align="start">
                  <div>
                    <div><Typography.Text type="secondary">Даты выбытия / прибытия</Typography.Text></div>
                    <DatePicker.RangePicker
                      format="DD.MM.YYYY"
                      value={finDates ?? [dayjs(req.date_start), dayjs(req.date_end)]}
                      onChange={(v) => setFinDates(v && v[0] && v[1] ? [v[0], v[1]] : null)}
                    />
                  </div>
                  <div>
                    <div><Typography.Text type="secondary">Город назначения</Typography.Text></div>
                    <Input style={{ width: 220 }}
                      value={finCity ?? req.destination_city}
                      onChange={(e) => setFinCity(e.target.value)} />
                  </div>
                  <div>
                    <div><Typography.Text type="secondary">№ командировки</Typography.Text></div>
                    <Input style={{ width: 160 }} value={finTripNumber} placeholder="напр. 7001234"
                      onChange={(e) => setFinTripNumber(e.target.value)} />
                  </div>
                  <div>
                    <div><Typography.Text type="secondary">Стоимость, ₽</Typography.Text></div>
                    <InputNumber style={{ width: 160 }} min={0} value={finCost ?? undefined}
                      onChange={(v) => setFinCost(typeof v === 'number' ? v : null)} />
                  </div>
                </Space>
                <Space wrap>
                  <Upload beforeUpload={(f) => { setFinTicket1(f); return false }}
                    onRemove={() => setFinTicket1(null)}
                    fileList={finTicket1 ? [{ uid: '1', name: finTicket1.name }] : []}
                    maxCount={1} accept=".pdf">
                    <Button icon={<UploadOutlined />}>Билет 1 (PDF)</Button>
                  </Upload>
                  <Upload beforeUpload={(f) => { setFinTicket2(f); return false }}
                    onRemove={() => setFinTicket2(null)}
                    fileList={finTicket2 ? [{ uid: '2', name: finTicket2.name }] : []}
                    maxCount={1} accept=".pdf">
                    <Button icon={<UploadOutlined />}>Билет 2 (PDF)</Button>
                  </Upload>
                </Space>
                <Button type="primary" loading={finBusy} onClick={doFinalize}>
                  Оформлено и финализировать
                </Button>
              </Space>
            </Card>
          )}
        </div>

        <div style={{ flex: '1 1 320px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Card title="Ход согласования">
            <Typography.Paragraph type="secondary" style={{ marginTop: 0, fontSize: 12 }}>
              Нажмите на любой этап, чтобы посмотреть его детали.
            </Typography.Paragraph>
            <Steps
              direction="vertical"
              size="small"
              current={currentIdx === -1 ? req.timeline.length : currentIdx}
              onChange={(idx) => setStageView(idx)}
              items={req.timeline.map((s) => ({
                title: s.stage_title,
                status: stepStatus(s.state),
                description: (
                  <>
                    <div>{s.state}</div>
                    {s.user_name && <div>{s.user_name}</div>}
                    {s.decided_at && <div>{dayjs(s.decided_at).format('DD.MM.YYYY HH:mm')}</div>}
                    {s.comment && <Typography.Text type="secondary">«{s.comment}»</Typography.Text>}
                  </>
                ),
              }))}
            />
          </Card>

          {!isEmployee && files.length > 0 && (
            <Card title="Документы">
              <Table<FileRow> rowKey="id" dataSource={files} size="small" pagination={false}
                scroll={{ x: 'max-content' }}
                columns={[
                  {
                    title: 'Файл', dataIndex: 'title',
                    render: (v, f) => (
                      <Space>
                        {f.file_type.startsWith('pdf') ? <FilePdfOutlined /> : <FileExcelOutlined />}
                        {v}
                      </Space>
                    ),
                  },
                  { title: 'Имя при загрузке', dataIndex: 'original_name', width: 280 },
                  { title: 'Когда', dataIndex: 'created_at', width: 150, render: (v) => dayjs(v).format('DD.MM.YYYY HH:mm') },
                  {
                    title: '', key: 'dl', width: 130,
                    render: (_, f) => (
                      <Button size="small" icon={<DownloadOutlined />} onClick={() => downloadFile(f)}>Скачать</Button>
                    ),
                  },
                ]} />
            </Card>
          )}

          <TaxiBlock requestId={req.id} status={req.taxi_status} error={req.taxi_error}
            rides={req.taxi_orders} onChanged={load}
            canConnect={
              (req.employee_name === me?.full_name || me?.role === 'admin')
              && new Date(req.date_end) >= new Date(new Date().toDateString())} />

          {!isEmployee && <Tabs
            items={[
              {
                key: 'mails',
                label: `Письма (${mails.length})`,
                children: (
                  <Table<MailRow> rowKey="id" dataSource={mails} size="small" pagination={false}
                    scroll={{ x: 'max-content' }}
                    columns={[
                      { title: 'Кому', dataIndex: 'to_email', width: 260 },
                      { title: 'Тема', dataIndex: 'subject' },
                      { title: 'Статус отправки', dataIndex: 'send_status', width: 260 },
                      { title: 'Когда', dataIndex: 'created_at', width: 150, render: (v) => dayjs(v).format('DD.MM.YYYY HH:mm') },
                    ]} />
                ),
              },
              {
                key: 'audit',
                label: `Журнал действий (${audit.length})`,
                children: (
                  <Table<AuditRow> rowKey="id" dataSource={audit} size="small" pagination={false}
                    scroll={{ x: 'max-content' }}
                    columns={[
                      { title: 'Кто', dataIndex: 'user_name', width: 220, render: (v) => v ?? '—' },
                      { title: 'Действие', dataIndex: 'action', width: 220 },
                      { title: 'Детали', dataIndex: 'details' },
                      { title: 'Когда', dataIndex: 'created_at', width: 150, render: (v) => dayjs(v).format('DD.MM.YYYY HH:mm') },
                    ]} />
                ),
              },
            ]}
          />}
        </div>
      </div>

      <Modal
        open={stageView !== null}
        title={stageView !== null ? `Этап: ${req.timeline[stageView]?.stage_title}` : ''}
        footer={<Button onClick={() => setStageView(null)}>Закрыть</Button>}
        onCancel={() => setStageView(null)}
      >
        {stageView !== null && (() => {
          const step = req.timeline[stageView]
          const history = req.decisions.filter((d) => d.stage === step.stage)
          return (
            <Space direction="vertical" size={10} style={{ width: '100%' }}>
              <Typography.Text>Состояние: <b>{step.state}</b></Typography.Text>
              {history.length === 0 && (
                <Typography.Text type="secondary">Решений по этому этапу ещё не было.</Typography.Text>
              )}
              {history.map((d) => (
                <Card key={d.id} size="small">
                  <div><b>{d.decision_title}</b> — {d.user_name ?? '—'}</div>
                  <div>{dayjs(d.created_at).format('DD.MM.YYYY HH:mm')}</div>
                  {d.comment && <Typography.Text type="secondary">«{d.comment}»</Typography.Text>}
                </Card>
              ))}
            </Space>
          )
        })()}
      </Modal>

      <Modal
        open={notifyOpen}
        title="Получатели писем по этапам"
        okText="Сохранить"
        cancelText="Отмена"
        confirmLoading={notifySaving}
        onOk={saveNotify}
        onCancel={() => setNotifyOpen(false)}
      >
        <Typography.Paragraph type="secondary">
          Пусто — письмо уйдёт получателю по умолчанию. Чтобы поменять или добавить —
          впишите адреса через запятую.
        </Typography.Paragraph>
        <Space direction="vertical" size={10} style={{ width: '100%' }}>
          {NOTIFY_ROLES.map((r) => (
            <div key={r.key}>
              <Typography.Text strong>{r.title}</Typography.Text>
              <Typography.Text type="secondary"> (по умолчанию: {r.def})</Typography.Text>
              <Input value={notifyValues[r.key] ?? ''} placeholder={r.def}
                onChange={(e) => setNotifyValues({ ...notifyValues, [r.key]: e.target.value })} />
            </div>
          ))}
        </Space>
      </Modal>

      <Modal
        open={modal !== null}
        title={modal?.title}
        okText="Подтвердить"
        cancelText="Отмена"
        confirmLoading={saving}
        onOk={doAction}
        onCancel={() => setModal(null)}
      >
        {modal?.action === 'approve' && req.stage === 'director_review' && (
          <Alert type="warning" showIcon style={{ marginBottom: 12 }}
            message="Вы уверены в согласовании командировки?"
            description="После вашего согласия портал сразу оформит командировку сам: сформирует
              «Титул», отправит письма и создаст документ в 1С:ЗУП — заявка перейдёт в статус
              «На подписании в СБИС». Отдельного шага оформления больше нет." />
        )}
        <Typography.Paragraph>
          {modal?.comment_required
            ? 'Укажите причину — при отказе комментарий обязателен:'
            : 'Комментарий (по желанию):'}
        </Typography.Paragraph>
        <Input.TextArea rows={3} value={comment} onChange={(e) => setComment(e.target.value)}
          placeholder={modal?.comment_required ? 'Причина отказа...' : 'Комментарий...'} />
      </Modal>
    </Space>
  )
}
