// Справочник: сотрудники (из выгрузок 1С) и нормы командировочных расходов.
// Выбранная вкладка живёт в адресе (?tab=limits) — чтобы можно было прислать ссылку
// сразу на лимиты и чтобы обновление страницы не сбрасывало вкладку.
import { Card, Tabs, Typography } from 'antd'
import { useSearchParams } from 'react-router-dom'
import EmployeesTab from './EmployeesTab'
import LimitsTab from './LimitsTab'

export default function EmployeesPage() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'limits' ? 'limits' : 'employees'

  return (
    <>
      <Typography.Title level={4} className="page-title" style={{ marginTop: 0, marginBottom: 16 }}>
        Справочник
      </Typography.Title>
      <Card>
        <Tabs activeKey={tab} onChange={(key) => setParams(key === 'limits' ? { tab: 'limits' } : {})}
          items={[
            { key: 'employees', label: 'Сотрудники', children: <EmployeesTab /> },
            { key: 'limits', label: 'Лимиты', children: <LimitsTab /> },
          ]} />
      </Card>
    </>
  )
}
