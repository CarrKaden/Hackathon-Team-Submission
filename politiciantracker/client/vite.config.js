import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// /api requests go to the FastAPI server, so the browser never needs API keys.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
})
