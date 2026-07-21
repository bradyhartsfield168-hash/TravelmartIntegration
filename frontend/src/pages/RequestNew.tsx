// Создание заявки на командировку (ТЗ v4.0):
// поля состава поездки и данных для лимитов + «окно сверки лимитов» перед отправкой.
import { useState, useEffect, useRef } from 'react'
import {
  App as AntdApp, Alert, Button, Card, Col, DatePicker, Form, Input, InputNumber,
  Modal, Row, Select, Space, Table, Tag, Typography,
} from 'antd'
import { useNavigate } from 'react-router-dom'
import dayjs, { type Dayjs } from 'dayjs'
import { api, errorText, type LimitResult, type LimitLine } from '../api'
import { SceneOfficeWide } from '../scenes'

interface FormValues {
  external_id?: string
  employee_name: string
  employee_email?: string
  employee_phone?: string
  destination_country: string
  destination_city: string
  dates: [Dayjs, Dayjs]
  budget?: string
  payer?: string
  route_info?: string
  purpose: string
  trip_composition: string
  transport_type?: string
  transport_class?: string
  transport_cost?: number
  accommodation_cost?: number
}

// Цели поездки (ТЗ v2.5): выбирает сотрудник при создании, значение идёт в Excel-отчёты
const PURPOSES = [
  { value: 'Участие в съезде' },
  { value: 'Решение рабочих вопросов' },
  { value: 'Встреча с партнёрами' },
  { value: 'Обучение' },
]

// Сайт TravelMart — сотрудник подбирает там билеты/отель, затем возвращается на портал
// и вписывает № командировки (схема-«мостик»; при подключении API станет автоматически).
const TRAVELMART_URL = 'https://smart.travelmart.ru'

// Классы билета зависят от вида транспорта
const CLASS_OPTIONS: Record<string, { value: string }[]> = {
  'авиа': [{ value: 'эконом' }, { value: 'комфорт' }, { value: 'бизнес' }],
  'ж/д': [{ value: 'плацкарт' }, { value: 'сидячий' }, { value: 'купе' }, { value: 'СВ' }, { value: 'люкс' }],
}

// Цвет итога проверки лимитов
const OVERALL_TAG: Record<string, { color: string }> = {
  within: { color: 'green' },
  exceeded: { color: 'red' },
  insufficient: { color: 'orange' },
  not_checked: { color: 'blue' },
}
const lineColor = (s: string) => (s === 'ok' ? 'green' : s === 'exceeded' ? 'red' : 'orange')

export default function RequestNew() {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(false)
  const { message } = AntdApp.useApp()

  // Состояние «окна сверки лимитов»
  const [checkOpen, setCheckOpen] = useState(false)
  const [checking, setChecking] = useState(false)
  const [preview, setPreview] = useState<LimitResult | null>(null)
  const [basePayload, setBasePayload] = useState<Record<string, unknown> | null>(null)
  const [overComment, setOverComment] = useState('')

  const [transportType, setTransportType] = useState<string | undefined>()

  // «Возврат из TravelMart»: открываем сайт в новой вкладке; когда сотрудник
  // возвращается на нашу вкладку — показываем окно-подсказку продолжить заявку.
  // (Настоящий авто-редирект с их сайта возможен только через платный SSO их
  // платформы; это — рабочий аналог целиком на нашей стороне.)
  const wentToTravelmart = useRef(false)
  const [returnPromptOpen, setReturnPromptOpen] = useState(false)

  const openTravelmart = () => {
    wentToTravelmart.current = true
    window.open(TRAVELMART_URL, '_blank', 'noopener,noreferrer')
  }

  useEffect(() => {
    const onBack = () => {
      if (wentToTravelmart.current && document.visibilityState === 'visible') {
        wentToTravelmart.current = false
        setReturnPromptOpen(true)
      }
    }
    document.addEventListener('visibilitychange', onBack)
    window.addEventListener('focus', onBack)
    return () => {
      document.removeEventListener('visibilitychange', onBack)
      window.removeEventListener('focus', onBack)
    }
  }, [])

  // Шаг 1: собрать данные и запросить проверку лимитов (заявка ещё НЕ создаётся)
  const onFinish = async (v: FormValues) => {
    const payload: Record<string, unknown> = {
      ...v,
      employee_email: v.employee_email?.trim() || undefined,
      dates: undefined,
      date_start: v.dates[0].format('YYYY-MM-DD'),
      date_end: v.dates[1].format('YYYY-MM-DD'),
    }
    setBasePayload(payload)
    setOverComment('')
    setChecking(true)
    setCheckOpen(true)
    try {
      const { data } = await api.post<LimitResult>('/requests/limit-preview', payload)
      setPreview(data)
    } catch (e) {
      message.error(errorText(e))
      setCheckOpen(false)
    } finally {
      setChecking(false)
    }
  }

  // Шаг 2: подтвердить и создать заявку (с комментарием, если есть превышение)
  const confirmCreate = async () => {
    if (!basePayload) return
    if (preview?.overall === 'exceeded' && !overComment.trim()) {
      message.warning('Есть превышение лимитов — укажите обязательный комментарий.')
      return
    }
    setLoading(true)
    try {
      const payload = { ...basePayload, over_limit_comment: overComment.trim() || undefined }
      const { data } = await api.post('/requests', payload)
      message.success(`Заявка №${data.id} создана и отправлена на согласование`)
      navigate(`/requests/${data.id}`)
    } catch (e) {
      message.error(errorText(e))
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
    <div className="scene-bg" aria-hidden>
      <SceneOfficeWide />
    </div>
    <div className="scene-fg">
    {/* форма шире и по центру — равные отступы от рам окна (переплёты симметричны центру сцены) */}
    <Card title="Новая заявка на командировку" style={{ maxWidth: 1180, margin: '0 auto' }}>
      <Alert type="info" showIcon style={{ marginBottom: 16 }}
        message="Сначала подберите билеты и отель в TravelMart"
        description={
          <Space direction="vertical" size={6}>
            <Typography.Text>
              Оформите билеты/гостиницу на сайте TravelMart, затем вернитесь сюда, впишите
              № командировки с сайта и заполните заявку — она уйдёт на согласование.
            </Typography.Text>
            <Button type="primary" onClick={openTravelmart}>
              Перейти в TravelMart ↗
            </Button>
          </Space>
        } />
      <Form<FormValues> layout="vertical" onFinish={onFinish}
        initialValues={{ destination_country: 'Россия', trip_composition: 'билеты и отель' }}>
        <Row gutter={16}>
          <Col span={12}>
            <Form.Item name="employee_name" label="ФИО командируемого сотрудника"
              rules={[{ required: true, min: 3, message: 'Укажите ФИО' }]}>
              <Input placeholder="Антипов Степан Александрович" />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="employee_email" label="Почта сотрудника"
              rules={[{ type: 'email', message: 'Некорректная почта',
                transform: (v) => String(v ?? '').trim() }]}>
              <Input placeholder="name@medfarmu.ru" />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="employee_phone" label="Телефон">
              <Input placeholder="+7..." />
            </Form.Item>
          </Col>
        </Row>

        <Row gutter={16}>
          <Col span={6}>
            <Form.Item name="destination_country" label="Страна назначения" rules={[{ required: true }]}>
              <Input />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="destination_city" label="Город назначения"
              rules={[{ required: true, message: 'Укажите город' }]}>
              <Input placeholder="Санкт-Петербург" />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="dates" label="Даты командировки (выбытие — прибытие)"
              rules={[{ required: true, message: 'Укажите даты' }]}>
              <DatePicker.RangePicker format="DD.MM.YYYY" style={{ width: '100%' }}
                disabledDate={(d) => d.isBefore(dayjs().startOf('day'))} />
            </Form.Item>
          </Col>
        </Row>

        <Row gutter={16}>
          <Col span={8}>
            <Form.Item name="purpose" label="Цель поездки (пойдёт в отчёты)"
              rules={[{ required: true, message: 'Выберите цель поездки' }]}>
              <Select placeholder="Выберите цель" options={PURPOSES} />
            </Form.Item>
          </Col>
          <Col span={8}>
            <Form.Item name="trip_composition" label="Состав поездки"
              rules={[{ required: true, message: 'Выберите состав' }]}>
              <Select options={[
                { value: 'только билеты' }, { value: 'только отель' }, { value: 'билеты и отель' }]} />
            </Form.Item>
          </Col>
          <Col span={8}>
            <Form.Item name="payer" label="За счёт средств (плательщик — для документов)">
              <Select allowClear placeholder="Выберите"
                options={[{ value: 'МФД' }, { value: 'МФО' }, { value: 'ИП Бордей' }]} />
            </Form.Item>
          </Col>
        </Row>

        {/* Данные для автопроверки лимитов */}
        <Typography.Text type="secondary">Данные для проверки лимитов:</Typography.Text>
        <Row gutter={16} style={{ marginTop: 8 }}>
          <Col span={6}>
            <Form.Item name="transport_type" label="Транспорт">
              <Select allowClear placeholder="Вид"
                onChange={(v) => setTransportType(v)}
                options={[{ value: 'авиа' }, { value: 'ж/д' }, { value: 'нет' }]} />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="transport_class" label="Класс билета">
              <Select allowClear placeholder="Класс"
                disabled={!transportType || transportType === 'нет'}
                options={CLASS_OPTIONS[transportType ?? ''] ?? []} />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="transport_cost" label="Стоимость билетов, ₽">
              <InputNumber min={0} style={{ width: '100%' }} placeholder="напр. 4500" />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="accommodation_cost" label="Проживание, ₽/сутки">
              <InputNumber min={0} style={{ width: '100%' }} placeholder="напр. 6000" />
            </Form.Item>
          </Col>
        </Row>

        <Row gutter={16}>
          <Col span={6}>
            <Form.Item name="external_id" label="№ командировки из TravelMart"
              tooltip="Номер, который присвоил сайт TravelMart после подбора билетов">
              <Input placeholder="6822975" />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="budget" label="Бюджет">
              <Input placeholder="10 149 ₽" />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="route_info" label="Маршрут и заказанные услуги">
              <Input placeholder="Ж/Д Москва — Санкт-Петербург; обратно ..." />
            </Form.Item>
          </Col>
        </Row>

        <Button type="primary" htmlType="submit">Проверить лимиты и отправить</Button>
        <Button style={{ marginLeft: 8 }} onClick={() => navigate('/')}>Отмена</Button>
      </Form>
    </Card>
    </div>

    {/* Окно-подсказка: сотрудник вернулся из TravelMart */}
    <Modal
      open={returnPromptOpen}
      title="С возвращением из TravelMart!"
      okText="Продолжить заявку"
      cancelText="Ещё не оформил"
      onOk={() => setReturnPromptOpen(false)}
      onCancel={() => setReturnPromptOpen(false)}
    >
      <Typography.Paragraph>
        Оформили билеты и гостиницу? Впишите <b>№ командировки из TravelMart</b> и заполните
        остальные поля — заявка уйдёт на согласование.
      </Typography.Paragraph>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
        Если ещё не закончили — вернитесь на вкладку TravelMart и завершите подбор.
      </Typography.Paragraph>
    </Modal>

    {/* Окно сверки лимитов */}
    <Modal
      open={checkOpen}
      title="Сверка с лимитами командировки"
      okText={preview?.overall === 'exceeded' ? 'Отправить с превышением' : 'Отправить на согласование'}
      cancelText="Изменить"
      confirmLoading={loading}
      okButtonProps={{ disabled: checking || !preview }}
      onOk={confirmCreate}
      onCancel={() => setCheckOpen(false)}
      width={720}
    >
      {checking && <Alert type="info" showIcon message="Проверяю лимиты…" />}
      {!checking && preview && (
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Space wrap>
            <Tag color={OVERALL_TAG[preview.overall]?.color ?? 'blue'} style={{ fontSize: 14 }}>
              {preview.overall_title ?? preview.overall}
            </Tag>
            <Typography.Text type="secondary">Категория: {preview.category_title}</Typography.Text>
          </Space>

          {!preview.employee_found && (
            <Alert type="warning" showIcon
              message="Сотрудник не найден в справочнике"
              description={'Категория лимитов взята по умолчанию (Старший менеджер/прочие), '
                + 'а руководитель отдела не определён — заявка уйдёт сразу директору. '
                + 'Проверьте ФИО и организацию.'} />
          )}

          <Alert type="info" showIcon message={preview.approver} />

          <Table<LimitLine> rowKey="item" dataSource={preview.lines} size="small" pagination={false}
            columns={[
              { title: 'Показатель', dataIndex: 'item' },
              { title: 'В заявке', dataIndex: 'value', width: 150 },
              { title: 'Лимит', dataIndex: 'limit', width: 160 },
              {
                title: 'Итог', dataIndex: 'status', width: 120,
                render: (s: string) => (
                  <Tag color={lineColor(s)}>
                    {s === 'ok' ? 'в пределах' : s === 'exceeded' ? 'превышение' : 'нет данных'}
                  </Tag>
                ),
              },
            ]} />

          {preview.overall === 'exceeded' && (
            <>
              <Alert type="error" showIcon
                message="Обнаружено превышение лимитов"
                description={'Чтобы отправить заявку на согласование, укажите обязательный комментарий — '
                  + 'причину превышения (её увидят руководитель и директор).'} />
              <Input.TextArea rows={3} value={overComment}
                onChange={(e) => setOverComment(e.target.value)}
                placeholder="Например: не было мест в купе, ехали в СВ; согласовано устно с руководителем" />
            </>
          )}
          {preview.overall === 'insufficient' && (
            <Alert type="warning" showIcon
              message="Недостаточно данных для полной проверки"
              description={'Часть данных (класс билета/стоимость) не указана — часть лимитов '
                + 'не проверена. Можно отправить, но руководителю и директору стоит проверить вручную.'} />
          )}
        </Space>
      )}
    </Modal>
    </>
  )
}
