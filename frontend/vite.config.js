import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Forward /api to the local FastAPI server so the frontend can run against a
// relative base URL (VITE_API_URL=/api). That mirrors the single-origin
// production deploy, where the backend serves this bundle itself.
const apiProxyTarget = process.env.VITE_DEV_API_PROXY || 'http://localhost:8000'

const proxy = {
  '/api': {
    target: apiProxyTarget,
    changeOrigin: true,
  },
}

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
})
