import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The dev server proxies /api to the FastAPI backend, so the browser talks to one origin.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': process.env.VITE_API_URL ?? 'http://localhost:8000',
      '/health': process.env.VITE_API_URL ?? 'http://localhost:8000',
    },
  },
})
