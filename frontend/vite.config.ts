import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Настройка сборщика: запросы к /api перенаправляются на наш backend (порт 8000)
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
