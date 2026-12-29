import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

/** Écrit dist/sw.js avec la liste des fichiers construits et une version tirée de leur contenu. */
function serviceWorker(): Plugin {
  let out = ''
  return {
    name: 'service-worker',
    apply: 'build',
    configResolved(config) {
      out = join(config.root, config.build.outDir)
    },
    closeBundle() {
      const files = readdirSync(out, { recursive: true, withFileTypes: true })
        .filter((entry) => entry.isFile() && entry.name !== 'sw.js')
        .map((entry) => join(entry.parentPath, entry.name))
        .sort()
      const source = readFileSync('src/sw.js', 'utf8')
      const hash = createHash('sha256').update(source)
      for (const file of files) hash.update(readFileSync(file))
      const urls = files.map((file) => `/${relative(out, file).split(sep).join('/')}`.replace('/index.html', '/'))
      const code = source
        .replace('__FILES__', JSON.stringify(urls))
        .replace('__VERSION__', hash.digest('hex').slice(0, 12))
      writeFileSync(join(out, 'sw.js'), code)
    },
  }
}

export default defineConfig({
  plugins: [react(), serviceWorker()],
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
