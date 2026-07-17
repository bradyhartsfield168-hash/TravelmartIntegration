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
        // Фирменная тема: СИНИЙ / КРАСНЫЙ / БЕЛЫЙ, умеренный футуризм
        token: {
          colorPrimary: '#1e56c8',
          colorInfo: '#1e56c8',
          colorLink: '#1e56c8',
          colorError: '#e03a4e',
          // Встроенные анимации Ant Design выключены: на удалённом рабочем столе
          // они оставляли текст всплывающих уведомлений размытым. Плавность даём
          // своими CSS-переходами (index.css).
          motion: false,
          borderRadius: 10,
          colorBgLayout: '#f4f6fb',
          fontFamily:
            "'Inter', -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
          colorText: '#17233a',
          colorTextSecondary: '#5b6b7f',
        },
        components: {
          Layout: { headerBg: '#ffffff', headerHeight: 64, headerPadding: '0 32px' },
          Card: { borderRadiusLG: 12, headerFontSize: 15 },
          Table: { headerBg: '#f7f9fc', headerColor: '#3c4b60', rowHoverBg: '#f0f5fc' },
          Button: { controlHeight: 36, fontWeight: 500 },
          Steps: { iconSize: 28 },
          Tag: { borderRadiusSM: 6 },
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
