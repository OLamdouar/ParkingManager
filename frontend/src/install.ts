/** Installation sur l'écran d'accueil, et service worker pour l'ouverture sans réseau. */

/** Événement de Chrome et Edge, absent des types de TypeScript. */
interface InstallPrompt extends Event {
  prompt: () => Promise<void>
}
let prompt: InstallPrompt | null = null
const listeners = new Set<() => void>()

function update(next: InstallPrompt | null) {
  prompt = next
  listeners.forEach((listener) => listener())
}

export function prepareInstall() {
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault() // le bouton de la page Profil la remplace
    update(event as InstallPrompt)
  })
  window.addEventListener('appinstalled', () => update(null))
  // Le navigateur ne l'accepte qu'en HTTPS ou sur localhost
  if (import.meta.env.PROD && 'serviceWorker' in navigator)
    navigator.serviceWorker.register('/sw.js').catch((error) => console.warn('Mode hors connexion indisponible', error))
}

export const installPrompt = {
  subscribe(listener: () => void) {
    listeners.add(listener)
    return () => listeners.delete(listener)
  },
  get: () => prompt,
  async show() {
    const current = prompt
    update(null) // ne peut servir qu'une fois
    await current?.prompt()
  },
}
