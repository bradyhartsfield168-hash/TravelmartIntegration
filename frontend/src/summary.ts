// Плитки сводки над таблицей заявок. Считаются из уже загруженного списка
// /api/requests — отдельных запросов к серверу не требуется.
import dayjs from 'dayjs'
import type { RequestItem } from './api'

export interface Tile {
  key: string
  label: string
  value: number
  tone?: 'primary' | 'warn'   // primary — синяя рамка, warn — янтарное число
  tab?: string                // на какую вкладку переключить по клику
}

const isOverLimit = (r: RequestItem) =>
  r.limit_result?.overall === 'exceeded' || r.needs_fact_explanation

const doneLast30 = (r: RequestItem) =>
  r.status === 'Завершено' && dayjs(r.updated_at).isAfter(dayjs().subtract(30, 'day'))

export function summaryTiles(rows: RequestItem[], role: string | undefined): Tile[] {
  const mine = rows.filter((r) => r.is_mine)
  const queue = rows.filter((r) => r.in_my_queue)

  if (role === 'dept_head') {
    return [
      { key: 'queue', label: 'Ждут моего решения', value: queue.length, tone: 'primary', tab: 'queue' },
      { key: 'work', label: 'В работе в отделе', value: rows.filter((r) => r.status === 'В процессе').length, tab: 'all' },
      { key: 'over', label: 'С превышением лимита', value: rows.filter(isOverLimit).length, tone: 'warn', tab: 'all' },
      { key: 'done', label: 'Завершено за 30 дней', value: rows.filter(doneLast30).length, tab: 'all' },
    ]
  }
  if (role === 'director') {
    return [
      { key: 'queue', label: 'Ждут моего решения', value: queue.length, tone: 'primary', tab: 'queue' },
      { key: 'over', label: 'Из них с превышением', value: queue.filter(isOverLimit).length, tone: 'warn', tab: 'queue' },
      { key: 'mine', label: 'Мои заявки', value: mine.length, tab: 'mine' },
    ]
  }
  if (role === 'hr' || role === 'office_manager' || role === 'admin') {
    return [
      { key: 'ticketing', label: 'Ждут оформления', value: rows.filter((r) => r.stage === 'office_manager').length, tone: 'primary', tab: 'all' },
      { key: 'work', label: 'В работе', value: rows.filter((r) => r.status === 'В процессе').length, tab: 'all' },
      { key: 'stopped', label: 'Остановлены (нужно пояснение)', value: rows.filter((r) => r.needs_fact_explanation).length, tone: 'warn', tab: 'all' },
      { key: 'done', label: 'Завершено за 30 дней', value: rows.filter(doneLast30).length, tab: 'all' },
    ]
  }
  // Сотрудник
  return [
    { key: 'work', label: 'Мои в работе', value: mine.filter((r) => r.status === 'В процессе').length, tone: 'primary', tab: 'mine' },
    { key: 'done', label: 'Завершено', value: mine.filter((r) => r.status === 'Завершено').length, tab: 'mine' },
    { key: 'rejected', label: 'Отказано', value: mine.filter((r) => r.status === 'Согласование невозможно').length, tab: 'mine' },
  ]
}
