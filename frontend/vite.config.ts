import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig(({ command, isPreview }) => {
  const localDev = command === 'serve' && !isPreview
  return {
    plugins: [react()],
    // Dev uses no .env files or inherited VITE_ settings. Builds keep the root env.
    envDir: localDev ? false : fileURLToPath(new URL('../', import.meta.url)),
    envPrefix: localDev ? [] : 'VITE_',
    define: { 'import.meta.env.SETTOSOCIAL_LOCAL_DEV': JSON.stringify(localDev) },
    server: {
      host: 'localhost',
      port: 5173,
      strictPort: true,
      proxy: {
        '/api': localDev ? 'http://127.0.0.1:8001' : 'http://127.0.0.1:8000',
      },
    },
  }
})
