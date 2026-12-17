import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

// Build-time environment:
//   VITE_BASE_PATH    - public path of the app (e.g. /meeting-notes-to-pdf/ for GitHub Pages)
//   VITE_API_BASE_URL - origin of the backend when it is hosted separately (e.g. Render)
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '')
  return {
    base: env.VITE_BASE_PATH || '/',
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8000',
          changeOrigin: true,
        },
      },
    },
  }
})
