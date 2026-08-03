// Создание заявки на командировку (ТЗ v4.0):
// поля состава поездки и данных для лимитов + «окно сверки лимитов» перед отправкой.
import { useState } from 'react'
import {
  App as AntdApp, Alert, Button, Card, Col, DatePicker, Form, Input, InputNumber,
  Modal, Row, Select, Space, Switch, Table, Tag, Typography,
} from 'antd'
import { useNavigate } from 'react-router-dom'
import dayjs, { type Dayjs } from 'dayjs'
import { api, errorText, type LimitResult, type LimitLine } from '../api'
import { OVERALL_TAG, LINE_TAG, lineColor } from '../limits-ui'
import { PROVIDER } from '../provider'

// Юр. лица, у которых есть кабинет корпоративного такси. Список повторяет серверный
// (integrations/taxi_yandex.py::TAXI_ORGS) — он здесь только чтобы гасить переключатель;
// настоящую проверку делает сервер.
const TAXI_ORGS = ['МФД', 'МФО']

interface FormValues {
  external_id?: string
  employee_name: string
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
  taxi_wanted?: boolean
}

// Цели поездки (ТЗ v2.5): выбирает сотрудник при создании, значение идёт в Excel-отчёты
const PURPOSES = [
  { value: 'Участие в съезде' },
  { value: 'Решение рабочих вопросов' },
  { value: 'Встреча с партнёрами' },
  { value: 'Обучение' },
]

// Сайт поставщика — сотрудник подбирает там билеты/отель, затем возвращается на портал
// и вписывает № командировки (схема-«мостик»; при подключении API станет автоматически).
// Название и адрес — в src/provider.ts, одно место на весь интерфейс.

// Классы билета зависят от вида транспорта
const CLASS_OPTIONS: Record<string, { value: string }[]> = {
  'авиа': [{ value: 'эконом' }, { value: 'комфорт' }, { value: 'бизнес' }],
  'ж/д': [{ value: 'плацкарт' }, { value: 'сидячий' }, { value: 'купе' }, { value: 'СВ' }, { value: 'люкс' }],
}

export default function RequestNew() {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(false)
  const { message } = AntdApp.useApp()
  const [form] = Form.useForm<FormValues>()

  const me = JSON.parse(localStorage.getItem('user') ?? 'null') as { role?: string; full_name?: string } | null
  const isEmployee = me?.role === 'employee'

  // Состояние «окна сверки лимитов»
  const [checkOpen, setCheckOpen] = useState(false)
  const [checking, setChecking] = useState(false)
  const [preview, setPreview] = useState<LimitResult | null>(null)
  const [basePayload, setBasePayload] = useState<Record<string, unknown> | null>(null)
  const [overComment, setOverComment] = useState('')

  const [transportType, setTransportType] = useState<string | undefined>()
  const [composition, setComposition] = useState<string>('билеты и отель')
  const noTickets = composition === 'только отель'
  const noHotel = composition === 'только билеты'

  // Шаг 1: собрать данные и запросить проверку лимитов (заявка ещё НЕ создаётся)
  const onFinish = async (v: FormValues) => {
    const payload: Record<string, unknown> = {
      ...v,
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
    <Card title="Новая заявка на командировку" style={{ maxWidth: 900, margin: '0 auto' }}>
      <Alert type="info" showIcon style={{ marginBottom: 16 }}
        message="Как бронировать"
        description={`Заполните заявку и сохраните её — затем в карточке нажмите «Перейти к поставщику»:
          маршрут и даты уже будут подставлены. Данные о брони вернутся в заявку сами.`} />
      <Form<FormValues> form={form} layout="vertical" onFinish={onFinish}
        initialValues={{ destination_country: 'Россия', trip_composition: 'билеты и отель',
                         ...(isEmployee ? { employee_name: me?.full_name } : {}) }}>
        {/* Во всех рядах формы align="bottom": поля выравниваются по нижнему краю,
            поэтому подпись из двух строк не сдвигает соседние поля вниз. */}
        <Typography.Title level={5} style={{ marginTop: 0 }}>Кто едет</Typography.Title>
        <Row gutter={16} align="bottom">
          <Col span={12}>
            <Form.Item name="employee_name" label="ФИО командируемого сотрудника"
              rules={[{ required: true, min: 3, message: 'Укажите ФИО' }]}
              tooltip={isEmployee ? 'Заявка создаётся на вас' : 'Почта подтянется автоматически по ФИО'}>
              <Input placeholder="Антипов Степан Александрович" disabled={isEmployee} />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item noStyle shouldUpdate={(a, b) => a.payer !== b.payer}>
              {({ getFieldValue }) => {
                const org = getFieldValue('payer')
                const allowed = TAXI_ORGS.includes(org)
                return (
                  <Form.Item name="taxi_wanted" valuePropName="checked" label="Корпоративное такси"
                    extra={org && !allowed ? `Для ${org} корпоративное такси не подключено` : undefined}
                    tooltip="Портал откроет вам корпоративную оплату в приложении Яндекс Go на даты командировки. Машину закажете сами в приложении. Если сейчас откажетесь — сможете подключить позже в карточке заявки.">
                    <Switch disabled={!allowed} checkedChildren="нужно" unCheckedChildren="не нужно" />
                  </Form.Item>
                )
              }}
            </Form.Item>
          </Col>
          <Col span={6}>
            {/* Телефон нужен ТОЛЬКО для такси: в остальном он лишь контактная строка
                в письмах. Поэтому поле появляется вместе с переключателем, а не висит
                у всех. Подпись — в подсказке у ярлыка, а не под полем: текст под полем
                растягивал колонку и сбивал выравнивание соседних полей по низу. */}
            <Form.Item noStyle shouldUpdate={(a, b) => a.taxi_wanted !== b.taxi_wanted}>
              {({ getFieldValue }) => getFieldValue('taxi_wanted') ? (
                <Form.Item name="employee_phone" label="Телефон"
                  tooltip="Номер, на котором установлен Яндекс Go — на него подключится корпоративная оплата"
                  rules={[{ required: true, message: 'Для корпоративного такси нужен номер телефона' }]}>
                  <Input placeholder="+7..." />
                </Form.Item>
              ) : null}
            </Form.Item>
          </Col>
        </Row>

        <Typography.Title level={5}>Куда и когда</Typography.Title>
        <Row gutter={16} align="bottom">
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
        <Row gutter={16} align="bottom">
          <Col span={8}>
            <Form.Item name="purpose" label="Цель поездки (пойдёт в отчёты)"
              rules={[{ required: true, message: 'Выберите цель поездки' }]}>
              <Select placeholder="Выберите цель" options={PURPOSES} />
            </Form.Item>
          </Col>
        </Row>

        <Typography.Title level={5}>Что бронируем и за сколько</Typography.Title>
        <Row gutter={16} align="bottom">
          <Col span={8}>
            <Form.Item name="trip_composition" label="Состав поездки"
              rules={[{ required: true, message: 'Выберите состав' }]}>
              <Select onChange={(v) => {
                setComposition(v)
                // Гасим поля неиспользуемого раздела — иначе прежние значения
                // всё равно уходят на сервер и портят проверку лимитов
                form.setFieldsValue(v === 'только отель'
                  ? { transport_type: undefined, transport_class: undefined, transport_cost: undefined }
                  : v === 'только билеты' ? { accommodation_cost: undefined } : {})
              }} options={[
                { value: 'только билеты' }, { value: 'только отель' }, { value: 'билеты и отель' }]} />
            </Form.Item>
          </Col>
          <Col span={8}>
            <Form.Item name="payer" label="Юридическое лицо"
              tooltip="Организация-плательщик: нужна бухгалтерии для закрывающих документов и определяет кабинет корпоративного такси">
              <Select allowClear placeholder="Выберите"
                onChange={(v) => { if (!TAXI_ORGS.includes(v)) form.setFieldsValue({ taxi_wanted: false }) }}
                options={[{ value: 'МФД' }, { value: 'МФО' }, { value: 'GreenEmpire' }]} />
            </Form.Item>
          </Col>
          <Col span={8}>
            <Form.Item name="transport_type" label="Транспорт">
              <Select allowClear placeholder="Вид" disabled={noTickets}
                onChange={(v) => { setTransportType(v); form.setFieldsValue({ transport_class: undefined }) }}
                options={[{ value: 'авиа' }, { value: 'ж/д' }, { value: 'нет' }]} />
            </Form.Item>
          </Col>
        </Row>
        <Row gutter={16} align="bottom">
          <Col span={6}>
            <Form.Item name="transport_class" label="Класс билета">
              <Select allowClear placeholder="Класс"
                disabled={noTickets || !transportType || transportType === 'нет'}
                options={CLASS_OPTIONS[transportType ?? ''] ?? []} />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="transport_cost" label="Стоимость билетов, ₽">
              <InputNumber min={0} style={{ width: '100%' }} disabled={noTickets} placeholder="напр. 4500" />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="accommodation_cost" label="Проживание, ₽/сутки">
              <InputNumber min={0} style={{ width: '100%' }} disabled={noHotel} placeholder="напр. 6000" />
            </Form.Item>
          </Col>
        </Row>

        <Row gutter={16} align="bottom">
          <Col span={6}>
            <Form.Item name="external_id" label="№ командировки"
              tooltip={`Номер, который присвоил сайт ${PROVIDER.name} после подбора билетов`}>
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
          <Alert
            type={preview.overall === 'within' ? 'success'
                : preview.overall === 'exceeded' ? 'warning'
                : preview.overall === 'insufficient' ? 'info' : 'info'}
            showIcon
            style={{ marginBottom: 12 }}
            message={preview.overall_title ?? OVERALL_TAG[preview.overall]}
            description={preview.approver} />

          <Typography.Text type="secondary">Категория: {preview.category_title}</Typography.Text>

          {!preview.employee_found && (
            <Alert type="warning" showIcon
              message="Сотрудник не найден в справочнике"
              description={'Категория лимитов взята по умолчанию (Старший менеджер/прочие), '
                + 'а руководитель отдела не определён — заявка уйдёт сразу директору. '
                + 'Проверьте ФИО и организацию.'} />
          )}

          <Table<LimitLine> rowKey="item" dataSource={preview.lines} size="small" pagination={false}
            columns={[
              { title: 'Показатель', dataIndex: 'item' },
              { title: 'В заявке', dataIndex: 'value', width: 150 },
              { title: 'Лимит', dataIndex: 'limit', width: 160 },
              {
                title: 'Итог', dataIndex: 'status', width: 120,
                render: (s: LimitLine['status']) => (
                  <Tag color={lineColor(s)}>{LINE_TAG[s]}</Tag>
                ),
              },
            ]} />

          {preview.overall === 'exceeded' && (
            <Form.Item
              validateStatus={overComment.trim() ? undefined : 'error'}
              help={overComment.trim() ? undefined : 'При превышении лимитов комментарий обязателен'}>
              <Input.TextArea rows={3} value={overComment}
                onChange={(e) => setOverComment(e.target.value)}
                placeholder="Почему выбран вариант с превышением..." />
            </Form.Item>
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
