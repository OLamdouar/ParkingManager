import { useSyncExternalStore } from 'react'
import { installPrompt } from '../install'

const isApplePhone = /iPhone|iPad/.test(navigator.userAgent)
const isInstalled = () => window.matchMedia('(display-mode: standalone)').matches

/** Visible seulement si l'application peut être installée et ne l'est pas encore. */
export function InstallApp() {
  const prompt = useSyncExternalStore(installPrompt.subscribe, installPrompt.get)
  if (isInstalled() || !(prompt || isApplePhone)) return null
  return (
    <section className="panel">
      <h2>Sur votre téléphone</h2>
      {prompt ? (
        <>
          <p>Ajoutez ParkingManager à votre écran d'accueil pour l'ouvrir comme une application.</p>
          <button type="button" className="button button-quiet" onClick={installPrompt.show}>
            Installer l'application
          </button>
        </>
      ) : (
        <p>Dans Safari, touchez Partager, puis « Sur l'écran d'accueil ».</p>
      )}
    </section>
  )
}
