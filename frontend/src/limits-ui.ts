// Перевод кодов автопроверки лимитов в человеческий текст и цвет.
// Раньше эти лестницы были продублированы в RequestNew.tsx и RequestDetail.tsx.
import type { LimitResult } from './api'

type Overall = LimitResult['overall']
type LineStatus = 'ok' | 'exceeded' | 'unknown'

export const OVERALL_TAG: Record<Overall, string> = {
  within: 'В пределах лимитов',
  exceeded: 'Есть превышение лимитов',
  insufficient: 'Не хватает данных для проверки',
  not_checked: 'Лимиты не проверяются',
}

export const overallColor = (o: Overall): string =>
  o === 'within' ? 'green' : o === 'exceeded' ? 'red' : o === 'insufficient' ? 'orange' : 'default'

export const LINE_TAG: Record<LineStatus, string> = {
  ok: 'в норме', exceeded: 'превышение', unknown: 'нет данных',
}

export const lineColor = (s: LineStatus): string =>
  s === 'ok' ? 'green' : s === 'exceeded' ? 'red' : 'orange'
