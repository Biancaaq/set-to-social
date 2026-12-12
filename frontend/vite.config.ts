import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      // Frontend code calls /api/...; Vite forwards it to FastAPI, so no CORS setup is needed.
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
