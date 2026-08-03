// Общение с сервером: все запросы идут через этот модуль.
import axios from 'axios'

// timeout: сервер может принять соединение и зависнуть — без предела запрос висит вечно,
// а человек смотрит на «Входим…» без выхода. 15 секунд хватает любому нашему запросу.
export const api = axios.create({ baseURL: '/api', timeout: 15000 })

// К каждому запросу прикладываем токен (пропуск), если пользователь вошёл
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// Если сервер ответил «войдите заново» — отправляем на страницу входа
api.interceptors.response.use(
  (resp) => resp,
  (error) => {
    if (error.response?.status === 401 && window.location.pathname !== '/login') {
      localStorage.removeItem('token')
      localStorage.removeItem('user')
      window.location.href = '/login'
    }
    return Promise.reject(error)
  },
)

// --- Типы данных (зеркало схем сервера) ---

export interface User {
  id: number
  full_name: string
  email: string
  role: string
  role_title: string
}

export interface TimelineStep {
  stage: string
  stage_title: string
  state: string
  user_name: string | null
  comment: string | null
  decided_at: string | null
}

// Одна строка проверки лимитов (класс билета, проживание и т.п.)
export interface LimitLine {
  item: string
  value: string
  limit: string
  status: 'ok' | 'exceeded' | 'unknown'
  note: string
}

// Итог автопроверки лимитов (ТЗ v4.0)
export interface LimitResult {
  overall: 'within' | 'exceeded' | 'insufficient' | 'not_checked'
  overall_title?: string
  category: string
  category_title: string
  lines: LimitLine[]
  employee_found?: boolean
  dept_head_name?: string | null
  approver?: string
}

// Фактические данные о брони (снимок): пришли извне, сверены с планом и пересчитаны лимиты
export interface BookingFactData {
  trip_number: string | null
  date_departure: string | null
  date_arrival: string | null
  destination_city: string | null
  transport_type: string | null
  transport_class: string | null
  transport_cost: number | null
  accommodation_cost: number | null
}

export interface BookingFact {
  received_at: string
  fact: BookingFactData
  limit_result: LimitResult
}

export interface RequestItem {
  id: number
  external_id: string | null
  employee_name: string
  employee_email: string | null
  employee_phone: string | null
  destination_city: string
  destination_country: string
  date_start: string
  date_end: string
  budget: string | null
  payer: string | null
  route_info: string | null
  trip_type: string | null
  purpose: string | null
  stage: string
  stage_title: string
  status: string
  returned_by_director: boolean
  notify_overrides: Record<string, string[]> | null
  is_mine: boolean
  is_creator: boolean
  in_my_queue: boolean
  department: string | null
  // --- Цепочка ТЗ v4.0 ---
  employee_id: number | null
  dept_head_name: string | null
  dept_head_email: string | null
  trip_composition: string | null
  transport_type: string | null
  transport_class: string | null
  transport_cost: number | null
  accommodation_cost: number | null
  over_limit_comment: string | null
  limit_result: LimitResult | null
  // --- Фактическая бронь (сверка план/факт) ---
  booking_fact: BookingFact | null
  fact_over_limit_comment: string | null
  needs_fact_explanation: boolean
  // Корпоративное такси: портал открывает доступ, заказ сотрудник делает в приложении
  taxi_wanted?: boolean
  taxi_status?: string
  taxi_error?: string | null
  taxi_orders?: {
    order_id: string; started_at: string | null; source: string; destination: string
    tariff: string; status: string; cost: number | null
  }[] | null
  created_at: string
  updated_at: string
}

export interface RequestDetail extends RequestItem {
  decisions: {
    id: number
    stage: string
    stage_title: string
    user_name: string | null
    decision: string
    decision_title: string
    comment: string | null
    created_at: string
  }[]
  timeline: TimelineStep[]
}

export interface AvailableAction {
  action: string
  title: string
  comment_required: boolean
}

// Пояснение сотрудника, почему фактическая бронь превысила лимиты
export const addFactComment = (id: number, comment: string) =>
  api.post(`/requests/${id}/fact-comment`, { comment })

// Достаёт понятный текст ошибки из ответа сервера
export function errorText(e: unknown): string {
  const err = e as { response?: { data?: { detail?: unknown } }; message?: string }
  const detail = err.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d) => (d as { msg?: string }).msg ?? '').join('; ')
  return err.message ?? 'Неизвестная ошибка'
}
