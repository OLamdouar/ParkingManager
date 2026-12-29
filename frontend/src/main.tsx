import '@fontsource-variable/overpass/wght.css'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { App } from './App'
import { ToastProvider } from './components/Toast'
import { prepareInstall } from './install'
import { retryDelay, shouldRetry } from './retry'
import { SessionProvider } from './session'
import './styles.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: shouldRetry,
      retryDelay,
      staleTime: 2_000,
      // Hors connexion : afficher une erreur au lieu d'attendre sans fin le retour du réseau
      networkMode: 'always',
    },
    // Pas de nouvelle tentative automatique des écritures, sauf avec une clé (réservations)
    mutations: { retry: false, networkMode: 'always' },
  },
})

prepareInstall()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <SessionProvider>
          <BrowserRouter>
            <App />
          </BrowserRouter>
        </SessionProvider>
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
)
