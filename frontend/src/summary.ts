// Плитки сводки над таблицей заявок. Считаются из уже загруженного списка
// /api/requests — отдельных запросов к серверу не требуется.
//
// Плитка — это ОТБОР: клик оставляет в таблице только те заявки, которые она
// посчитала, повторный клик отбор снимает. Поэтому у плитки есть и вкладка,
// в которой она действует, и признак `match` — по нему считается число и по
// нему же фильтруется таблица. Так число на плитке всегда совпадает с тем,
// что человек увидит после клика.
import dayjs from 'dayjs'
import type { RequestItem } from './api'

export interface Tile {
  key: string
  label: string
  value: number
  tone?: 'primary' | 'warn'   // primary — синяя рамка, warn — янтарное число
  tab: string                 // вкладка, в которой действует отбор
  match: (r: RequestItem) => boolean
}

const isOverLimit = (r: RequestItem) =>
  r.limit_result?.overall === 'exceeded' || r.needs_fact_explanation

const doneLast30 = (r: RequestItem) =>
  r.status === 'Завершено' && dayjs(r.updated_at).isAfter(dayjs().subtract(30, 'day'))

const always = () => true

/** Заявки, которые показывает вкладка (до отбора плиткой и поиска по ФИО). */
export function rowsForTab(rows: RequestItem[], tab: string): RequestItem[] {
  if (tab === 'mine') return rows.filter((r) => r.is_mine)
  if (tab === 'queue') return rows.filter((r) => r.in_my_queue)
  return rows
}

export function summaryTiles(rows: RequestItem[], role: string | undefined): Tile[] {
  // Заготовки без чисел — число считается ниже одним правилом для всех плиток.
  let defs: Omit<Tile, 'value'>[]

  if (role === 'dept_head') {
    defs = [
      { key: 'queue', label: 'Ждут моего решения', tone: 'primary', tab: 'queue', match: always },
      { key: 'work', label: 'В работе в отделе', tab: 'all', match: (r) => r.status === 'В процессе' },
      { key: 'over', label: 'С превышением лимита', tone: 'warn', tab: 'all', match: isOverLimit },
      { key: 'done', label: 'Завершено за 30 дней', tab: 'all', match: doneLast30 },
    ]
  } else if (role === 'director') {
    defs = [
      { key: 'queue', label: 'Ждут моего решения', tone: 'primary', tab: 'queue', match: always },
      { key: 'over', label: 'Из них с превышением', tone: 'warn', tab: 'queue', match: isOverLimit },
      { key: 'mine', label: 'Мои заявки', tab: 'mine', match: always },
    ]
  } else if (role === 'hr' || role === 'office_manager' || role === 'admin') {
    defs = [
      { key: 'ticketing', label: 'Ждут оформления', tone: 'primary', tab: 'all',
        match: (r) => r.stage === 'office_manager' },
      { key: 'work', label: 'В работе', tab: 'all', match: (r) => r.status === 'В процессе' },
      { key: 'stopped', label: 'Остановлены (нужно пояснение)', tone: 'warn', tab: 'all',
        match: (r) => r.needs_fact_explanation },
      { key: 'done', label: 'Завершено за 30 дней', tab: 'all', match: doneLast30 },
    ]
  } else {
    // Сотрудник: все плитки считаются по его собственным заявкам (вкладка «Мои»)
    defs = [
      { key: 'work', label: 'Мои в работе', tone: 'primary', tab: 'mine',
        match: (r) => r.status === 'В процессе' },
      { key: 'done', label: 'Завершено', tab: 'mine', match: (r) => r.status === 'Завершено' },
      { key: 'rejected', label: 'Отказано', tab: 'mine',
        match: (r) => r.status === 'Согласование невозможно' },
    ]
  }

  return defs.map((d) => ({ ...d, value: rowsForTab(rows, d.tab).filter(d.match).length }))
}
