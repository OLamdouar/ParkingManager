/**
 * Service worker : l'application s'ouvre même sans réseau.
 *
 * Il garde les fichiers de l'application, jamais les réponses de l'API. À la construction,
 * vite.config.ts remplace la liste des fichiers et la version : une nouvelle version installe
 * un nouveau cache, puis supprime l'ancien.
 */
const FILES = __FILES__
const CACHE = 'parking-__VERSION__'

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(FILES.map((file) => new Request(file, { cache: 'reload' }))))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const { request } = event
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')) return
  if (request.mode === 'navigate')
    // Toujours la dernière version ; sans réseau, celle qui est gardée
    event.respondWith(fetch(request).catch(() => caches.match('/', { ignoreVary: true })))
  // ignoreVary : ces fichiers sont les mêmes pour tout le monde, quels que soient les en-têtes
  else event.respondWith(caches.match(request, { ignoreVary: true }).then((saved) => saved ?? fetch(request)))
})
