import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const api = { '/api': 'http://127.0.0.1:8000' }

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: api },
  preview: { port: 4173, proxy: api },
  build: {
    // One local dashboard bundle (React + Recharts); there is no network budget to meet.
    chunkSizeWarningLimit: 900,
  },
})
