import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    // Docker Desktop ne transmet pas toujours les événements de fichiers
    watch: { usePolling: process.env.VITE_USE_POLLING === 'true' },
    // Sans Docker (npm run dev) : l'API passe par la gateway. Dans Docker, nginx s'en charge.
    proxy: { '/api': 'http://localhost:8080' },
  },
})
