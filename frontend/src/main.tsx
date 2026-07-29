import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App as AntdApp, ConfigProvider } from 'antd'
import ruRU from 'antd/locale/ru_RU'
import dayjs from 'dayjs'
import 'dayjs/locale/ru'
import App from './App'
import './index.css'

// Всё приложение — на русском (тексты Ant Design и даты)
dayjs.locale('ru')

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ConfigProvider
      locale={ruRU}
      theme={{
        // Анимации Ant Design включены. Прежде они глушились (motion: false):
        // на удалённом рабочем столе (RDP) всплывающие уведомления размывались.
        // Запрет снят владельцем 2026-07-29. Если на RDP вернётся «мыло» —
        // глушить точечно только уведомления, а не всю тему.
        // Деловая тема: цвет = смысл. Синий — действия, зелёный — завершено,
        // янтарный — превышение лимита, красный — только ошибки и отказы.
        token: {
          colorPrimary: '#1e56c8',
          colorInfo: '#1e56c8',
          colorLink: '#1e56c8',
          colorSuccess: '#1a7f43',
          colorWarning: '#96610a',
          colorError: '#e03a4e',
          borderRadius: 6,
          colorBgLayout: '#f6f8fc',
          fontFamily: "-apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
          fontSize: 14,
          colorText: '#17233a',
          colorTextSecondary: '#64748b',
          colorBorderSecondary: '#e4eaf4',
        },
        components: {
          Layout: { headerBg: '#ffffff', headerHeight: 56, headerPadding: '0 20px',
                    siderBg: '#ffffff', bodyBg: '#f6f8fc' },
          Menu: { itemHeight: 38, itemSelectedBg: '#e8efff', itemSelectedColor: '#1e56c8',
                  itemMarginInline: 8, iconSize: 15 },
          Card: { borderRadiusLG: 8, headerFontSize: 14, paddingLG: 16 },
          Table: { headerBg: '#f8fafd', headerColor: '#475569', rowHoverBg: '#f3f7ff',
                   cellPaddingBlockSM: 8, borderColor: '#eef2f8' },
          Button: { controlHeight: 34, fontWeight: 500 },
          Tag: { borderRadiusSM: 10 },
          Steps: { iconSize: 22 },
        },
      }}
    >
      {/* AntdApp прокидывает тему (в т.ч. отключение анимаций) во всплывающие
          уведомления — иначе они создаются вне темы и на RDP выглядят размытыми */}
      <AntdApp>
        <App />
      </AntdApp>
    </ConfigProvider>
  </StrictMode>,
)
