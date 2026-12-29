import { useQueryClient, type QueryCache } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'

const RETRYING = 'retrying'

/** État des données de la page affichée, résumé en une chaîne : '' quand tout va bien. */
function readStatus(cache: QueryCache): string {
  const queries = cache.getAll().filter((q) => q.isActive())
  // Des données sont affichées, mais leur dernière actualisation a échoué
  const outdated = queries.find((q) => q.state.data !== undefined && q.state.status === 'error')
  if (outdated) return (outdated.state.error as Error).message
  if (queries.some((q) => q.state.fetchFailureCount > 0 && q.state.fetchStatus === 'fetching'))
    return RETRYING
  return ''
}

/** Bandeau commun à toutes les pages : nouvelle tentative en cours, ou données plus à jour. */
export function ConnectionStatus() {
  const queryClient = useQueryClient()
  const cache = queryClient.getQueryCache()
  const status = useSyncExternalStore(
    (onChange) => cache.subscribe(onChange),
    () => readStatus(cache),
  )
  return (
    <div role="status">
      {status === RETRYING ? (
        <p className="banner">Connexion difficile, nouvelle tentative en cours…</p>
      ) : (
        status && (
          <p className="banner banner-warning">
            <span>
              <strong>Données peut-être plus à jour.</strong> {status}
            </span>
            <button
              type="button"
              className="button button-quiet"
              onClick={() => queryClient.refetchQueries({ type: 'active' })}
            >
              Actualiser
            </button>
          </p>
        )
      )}
    </div>
  )
}
