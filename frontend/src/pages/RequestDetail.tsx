// Карточка заявки: данные, ход согласования, кнопки текущего этапа, журнал писем и действий.
import { useCallback, useEffect, useState } from 'react'
import {
  Alert, App as AntdApp, Button, Card, Descriptions, Input, Modal, Select, Space, Steps, Table, Tabs, Tag, Typography, Upload,
} from 'antd'
import { UploadOutlined, FileExcelOutlined, FilePdfOutlined, DownloadOutlined } from '@ant-design/icons'
import { useNavigate, useParams } from 'react-router-dom'
import dayjs from 'dayjs'
import { api, errorText, type AvailableAction, type RequestDetail, type User } from '../api'
import { StageBanner, StageBackground } from '../scenes'

const statusColor: Record<string, string> = {
  'В процессе': 'blue',
  'Завершено': 'green',
  'Согласование невозможно': 'red',
}

// Этапы рассылки и получатели по умолчанию (можно менять на каждой заявке — по ТЗ)
const NOTIFY_ROLES: { key: string; title: string; def: string }[] = [
  { key: 'dept_head', title: 'Руководитель отдела', def: 'по отделу сотрудника (из справочника)' },
  { key: 'director', title: 'Генеральный директор', def: 'nikolay.bordey@medfarmu.ru' },
  { key: 'office_manager', title: 'Офис-менеджер (оформление билетов)', def: 'irina.yudina@medfarmu.ru' },
  { key: 'hr', title: 'HR-отдел', def: 'hr@medfarmu.ru' },
  { key: 'accounting', title: 'Бухгалтерия (финальная отбивка)', def: 'co.buh@medfarmu.ru' },
  { key: 'employee', title: 'Командируемый сотрудник', def: 'почта из заявки' },
]

// Адрес сайта TravelMart для этапа оформления (схема-«мостик»: оформляем у них,
// отмечаем у нас; при подключении API этот шаг станет автоматическим)
const TRAVELMART_URL = 'https://smart.travelmart.ru'

// Цвет итога проверки лимитов
const overallColor: Record<string, string> = {
  within: 'green', exceeded: 'red', insufficient: 'orange', not_checked: 'blue',
}
const lineTag = (s: string) => (s === 'ok' ? 'green' : s === 'exceeded' ? 'red' : 'orange')

// Кнопки с «положительным» действием — синие, отказы — красные
const dangerActions = new Set(['reject', 'return'])

interface AuditRow { id: number; user_name: string | null; action: string; details: string | null; created_at: string }
interface MailRow { id: number; to_email: string; subject: string; send_status: string; created_at: string }
interface FileRow { id: number; file_type: string; title: string; original_name: string; created_at: string }
interface ParsedTrip {
  date_departure: string; date_arrival: string; days: number
  destination_city: string; passenger: string | null; swapped?: boolean
}

export default function RequestDetailPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { message } = AntdApp.useApp() // уведомления через тему — чёткие, без анимаций
  // Кто вошёл: от роли зависит, что показывать (Фаза 5 — права доступа)
  const me: User | null = JSON.parse(localStorage.getItem('user') ?? 'null')
  const isEmployee = me?.role === 'employee'
  const isDirector = me?.role === 'director'
  // Загружает файлы только HR; остальные участники (в т.ч. директор) видят их состояние
  const canDocs = me?.role === 'hr'
  // Директор может открыть любой этап согласования кликом по нему (окно с деталями)
  const [stageView, setStageView] = useState<number | null>(null)
  const [req, setReq] = useState<RequestDetail | null>(null)
  const [actions, setActions] = useState<AvailableAction[]>([])
  const [audit, setAudit] = useState<AuditRow[]>([])
  const [mails, setMails] = useState<MailRow[]>([])
  const [modal, setModal] = useState<AvailableAction | null>(null)
  const [comment, setComment] = useState('')
  const [saving, setSaving] = useState(false)
  // Документы (Фаза 2)
  const [files, setFiles] = useState<FileRow[]>([])
  const [fileDep, setFileDep] = useState<File | null>(null)
  const [fileArr, setFileArr] = useState<File | null>(null)
  const [parsed, setParsed] = useState<ParsedTrip | null>(null)
  const [tripType, setTripType] = useState<'МФД' | 'МФО'>('МФД')
  const [docsBusy, setDocsBusy] = useState(false)
  // Получатели писем (изменяемые по ТЗ)
  const [notifyOpen, setNotifyOpen] = useState(false)
  const [notifyValues, setNotifyValues] = useState<Record<string, string>>({})
  const [notifySaving, setNotifySaving] = useState(false)

  const load = useCallback(async () => {
    const [r, a] = await Promise.all([
      api.get<RequestDetail>(`/requests/${id}`),
      api.get<{ actions: AvailableAction[] }>(`/requests/${id}/available-actions`),
    ])
    setReq(r.data)
    setActions(a.data.actions)
    if (r.data.trip_type === 'МФД' || r.data.trip_type === 'МФО') setTripType(r.data.trip_type)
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

  // --- Документы (Фаза 2): загрузка билетов, формирование и скачивание Excel ---
  const hrStage = req.stage === 'hr_processing'

  // Загрузка запускается сама, как только выбраны оба файла (лишней кнопки нет)
  const uploadTickets = async (dep: File, arr: File) => {
    setDocsBusy(true)
    try {
      const form = new FormData()
      form.append('file_departure', dep)
      form.append('file_arrival', arr)
      const { data } = await api.post(`/requests/${req.id}/tickets`, form)
      setParsed(data.parsed)
      message.success('Билеты загружены и прочитаны')
      if (data.parsed.swapped) {
        message.info('Файлы в полях были перепутаны местами — система определила билеты по маршруту и расставила их правильно.', 6)
      }
      setFileDep(null)
      setFileArr(null)
      await load()
    } catch (e) {
      message.error(errorText(e))
    } finally {
      setDocsBusy(false)
    }
  }

  const generateExcel = async () => {
    setDocsBusy(true)
    try {
      // Цель поездки берётся из заявки (выбрал сотрудник при создании)
      const { data } = await api.post(`/requests/${req.id}/reports`, {
        trip_type: tripType,
      })
      const c = data.calculated
      message.success(
        `Excel сформирован: ${dayjs(c.date_departure).format('DD.MM.YYYY')} — ${dayjs(c.date_arrival).format('DD.MM.YYYY')}, `
        + `${c.days} сут. × 700 ₽ = ${c.payment} ₽`, 6)
      await load()
    } catch (e) {
      message.error(errorText(e))
    } finally {
      setDocsBusy(false)
    }
  }

  const deleteFile = async (f: FileRow) => {
    try {
      await api.delete(`/requests/${req.id}/files/${f.id}`)
      message.success('Файл удалён — можно прикрепить другой')
      setParsed(null)
      await load()
    } catch (e) {
      message.error(errorText(e))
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

  // Выбор файла: как только есть оба билета — сразу читаем их (без отдельной кнопки)
  const pickDep = {
    beforeUpload: (f: File) => {
      setFileDep(f)
      if (fileArr) uploadTickets(f, fileArr)
      return false
    },
    onRemove: () => setFileDep(null),
    maxCount: 1,
    accept: '.pdf',
  }
  const pickArr = {
    beforeUpload: (f: File) => {
      setFileArr(f)
      if (fileDep) uploadTickets(fileDep, f)
      return false
    },
    onRemove: () => setFileArr(null),
    maxCount: 1,
    accept: '.pdf',
  }

  // Ход согласования → шаги для отображения
  const stepStatus = (state: string): 'wait' | 'process' | 'finish' | 'error' => {
    if (state.startsWith('текущий')) return 'process'
    if (state === 'ожидается') return 'wait'
    if (state === 'отказано' || state === 'возвращено директором') return 'error'
    return 'finish'
  }
  const currentIdx = req.timeline.findIndex((s) => s.state.startsWith('текущий'))

  // Все сцены, кроме «отказа», тёмные — текст поверх фона делаем светлым и тёплым
  const darkScene = req.stage !== 'rejected'

  return (
    <>
    {/* Атмосферный фон этапа: вечер → ночь → аэропорт → полёт над облаками */}
    <div className="scene-bg" aria-hidden>
      <StageBackground stage={req.stage} />
    </div>
    <Space direction="vertical" size={16}
      className={`scene-fg${darkScene ? ' scene-dark' : ''}`} style={{ width: '100%' }}>
      <Space>
        <Button onClick={() => navigate('/')}>← К списку</Button>
        <Typography.Title level={3} className="page-title" style={{ margin: 0 }}>
          Заявка №{req.id}{req.external_id ? ` (на сайте №${req.external_id})` : ''}
        </Typography.Title>
        <Tag color={statusColor[req.status]} style={{ fontSize: 14 }}>{req.status}</Tag>
      </Space>

      {/* Сцена этапа: путь командировки — от проверки документов до заката из самолёта */}
      <div className="stage-banner" aria-hidden>
        <StageBanner stage={req.stage} />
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

      <Card title="Ход согласования"
        extra={!isEmployee && <Button size="small" onClick={openNotify}>Получатели писем</Button>}>
        {isDirector && (
          <Typography.Paragraph type="secondary" style={{ marginTop: 0, fontSize: 12 }}>
            Нажмите на любой этап, чтобы посмотреть его детали.
          </Typography.Paragraph>
        )}
        <Steps
          current={currentIdx === -1 ? req.timeline.length : currentIdx}
          onChange={isDirector ? (idx) => setStageView(idx) : undefined}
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

      {actions.length > 0 && (
        <Card title={`Действия на этапе «${req.stage_title}»`}>
          {req.stage === 'office_manager' && (
            <Alert type="info" showIcon style={{ marginBottom: 12 }}
              message="Как оформить билеты"
              description={'1) Нажмите «Перейти в TravelMart» и оформите заказ на сайте. '
                + '2) Вернитесь сюда и нажмите «Оформлено» — заявка перейдёт в HR-отдел. '
                + 'Билеты придут на почту сотруднику и в HR с сайта TravelMart.'} />
          )}
          <Space wrap>
            {req.stage === 'office_manager' && (
              <Button href={TRAVELMART_URL} target="_blank" rel="noopener noreferrer">
                Перейти в TravelMart ↗
              </Button>
            )}
            {actions.map((a) => (
              <Button key={a.action} type="primary" danger={dangerActions.has(a.action)}
                onClick={() => { setModal(a); setComment('') }}>
                {a.title}
              </Button>
            ))}
          </Space>
        </Card>
      )}

      <Card title="Данные заявки">
        <Descriptions bordered column={2} size="small">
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
          <Descriptions.Item label="За счёт средств">{req.payer ?? '—'}</Descriptions.Item>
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
            <Space wrap>
              <Tag color={overallColor[req.limit_result.overall] ?? 'blue'} style={{ fontSize: 14 }}>
                {req.limit_result.overall_title
                  ?? (req.limit_result.overall === 'within' ? 'В пределах лимитов'
                    : req.limit_result.overall === 'exceeded' ? 'Есть превышение лимитов'
                    : req.limit_result.overall === 'insufficient' ? 'Недостаточно данных'
                    : 'Не проверяется')}
              </Tag>
              <Typography.Text type="secondary">Категория: {req.limit_result.category_title}</Typography.Text>
            </Space>
            {req.over_limit_comment && (
              <Alert type="warning" showIcon message="Комментарий сотрудника к превышению"
                description={`«${req.over_limit_comment}»`} />
            )}
            <Table rowKey="item" dataSource={req.limit_result.lines} size="small" pagination={false}
              columns={[
                { title: 'Показатель', dataIndex: 'item' },
                { title: 'В заявке', dataIndex: 'value', width: 150 },
                { title: 'Лимит', dataIndex: 'limit', width: 160 },
                {
                  title: 'Итог', dataIndex: 'status', width: 130,
                  render: (s: string) => (
                    <Tag color={lineTag(s)}>
                      {s === 'ok' ? 'в пределах' : s === 'exceeded' ? 'превышение' : 'нет данных'}
                    </Tag>
                  ),
                },
              ]} />
          </Space>
        </Card>
      )}

      {!isEmployee && (hrStage || req.stage === 'closed' || files.length > 0) && (
        <Card title="Документы: билеты и Excel-отчёты">
          {!canDocs && (
            <Space direction="vertical" size={4} style={{ marginBottom: files.length ? 12 : 0 }}>
              <Typography.Text>
                Билет «Отправление» (выезд из Москвы): {files.some((f) => f.file_type === 'pdf_билет_отправление')
                  ? <Typography.Text type="success" strong>загружен ✓</Typography.Text>
                  : <Typography.Text type="danger" strong>не загружен</Typography.Text>}
              </Typography.Text>
              <Typography.Text>
                Билет «Прибытие» (возвращение в Москву): {files.some((f) => f.file_type === 'pdf_билет_прибытие')
                  ? <Typography.Text type="success" strong>загружен ✓</Typography.Text>
                  : <Typography.Text type="danger" strong>не загружен</Typography.Text>}
              </Typography.Text>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                PDF-билеты загружает HR-отдел на своём этапе.
              </Typography.Text>
            </Space>
          )}
          {canDocs && hrStage && (
            <Space direction="vertical" size={12} style={{ width: '100%' }}>
              <Typography.Text>
                Шаг 1. Прикрепите 2 PDF-билета — они прочитаются сразу, как только выбраны оба.
                Если файлы перепутаны местами — не страшно: система сама определит,
                какой билет «туда», а какой «обратно», по маршруту внутри билета.
              </Typography.Text>
              <Space wrap>
                <Upload {...pickDep} fileList={fileDep ? [{ uid: '1', name: fileDep.name }] : []}>
                  <Button icon={<UploadOutlined />} loading={docsBusy}>Отправление (выезд из Москвы)</Button>
                </Upload>
                <Upload {...pickArr} fileList={fileArr ? [{ uid: '2', name: fileArr.name }] : []}>
                  <Button icon={<UploadOutlined />} loading={docsBusy}>Прибытие (возвращение в Москву)</Button>
                </Upload>
              </Space>
              {docsBusy && <Alert type="info" showIcon message="Загружаю и читаю билеты…" />}

              {parsed && (
                <Alert type="success" showIcon message="Билеты прочитаны"
                  description={
                    `${parsed.passenger ?? 'ФИО не распознано'} · выезд ${dayjs(parsed.date_departure).format('DD.MM.YYYY')}, `
                    + `возвращение ${dayjs(parsed.date_arrival).format('DD.MM.YYYY')} (${parsed.days} сут.), `
                    + `город: ${parsed.destination_city}`
                  } />
              )}

              <Typography.Text>
                Шаг 2. Выберите тип командировки (МФД / МФО) и сформируйте единый отчёт «Титул».
                Цель поездки указана сотрудником при создании: <b>{req.purpose ?? '—'}</b>.
                Готовый «Титул» автоматически уйдёт письмом в бухгалтерскую компанию.
              </Typography.Text>
              <Space wrap>
                <Select value={tripType} onChange={setTripType} style={{ width: 120 }}
                  options={[{ value: 'МФД' }, { value: 'МФО' }]} />
                <Button type="primary" icon={<FileExcelOutlined />} onClick={generateExcel} loading={docsBusy}>
                  Сформировать Excel
                </Button>
              </Space>
            </Space>
          )}

          {files.length > 0 && (
            <Table<FileRow> rowKey="id" dataSource={files} size="small" pagination={false}
              style={{ marginTop: canDocs && hrStage ? 16 : 0 }}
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
                  title: '', key: 'dl', width: 210,
                  render: (_, f) => (
                    <Space>
                      <Button size="small" icon={<DownloadOutlined />} onClick={() => downloadFile(f)}>Скачать</Button>
                      {canDocs && hrStage && f.file_type.startsWith('pdf') && (
                        <Button size="small" danger onClick={() => deleteFile(f)}>Удалить</Button>
                      )}
                    </Space>
                  ),
                },
              ]} />
          )}
        </Card>
      )}

      {!isEmployee && <Tabs
        items={[
          {
            key: 'mails',
            label: `Письма (${mails.length})`,
            children: (
              <Table<MailRow> rowKey="id" dataSource={mails} size="small" pagination={false}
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
            description="После вашего согласия заявка перейдёт офис-менеджеру для оформления
              билетов в TravelMart. Билеты и ваучер на проживание (если оформлялся отель)
              будут отправлены сотруднику после оформления." />
        )}
        {modal?.action === 'issued' && (
          <Alert type="warning" showIcon style={{ marginBottom: 12 }}
            message="Подтвердите: заказ оформлен на сайте TravelMart"
            description={'Нажимайте «Оформлено» только после того, как билеты (и отель, если '
              + 'бронировался) действительно оформлены на сайте. Заявка перейдёт в HR-отдел, '
              + 'сотрудник получит уведомление.'} />
        )}
        {modal?.action === 'verified' && (
          <Alert type="warning" showIcon style={{ marginBottom: 12 }}
            message="Подтвердите: командировка будет создана в 1С:ЗУП"
            description={'После нажатия «Проверено» портал создаст документ «Командировка» в 1С:ЗУП, '
              + 'оттуда она автоматически попадёт в СБИС на подписание. Убедитесь, что билеты и «Титул» проверены.'} />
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
    </>
  )
}
