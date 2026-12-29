/**
 * Profil actif, mémorisé dans le navigateur.
 *
 * L'API n'a pas d'authentification : choisir un profil n'est pas une connexion
 * sécurisée, seulement une façon de dire qui utilise l'application.
 */
import { useQuery } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, ApiError, type User } from './api'

const KEY = 'parking.userId'

interface Session {
  userId: number | null
  user: User | undefined
  /** Échec du chargement du profil. */
  error: Error | null
  reload: () => void
  selectUser: (id: number | null) => void
}
const SessionContext = createContext<Session | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const [userId, setUserId] = useState<number | null>(() => Number(localStorage.getItem(KEY)) || null)
  const { data: user, error, refetch } = useQuery({
    queryKey: ['user', userId],
    queryFn: () => api.user(userId!),
    enabled: userId !== null,
  })

  function selectUser(id: number | null) {
    if (id === null) localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, String(id))
    setUserId(id)
  }

  // Le profil mémorisé a été supprimé
  const missing = error instanceof ApiError && error.status === 404
  useEffect(() => {
    if (missing) selectUser(null)
  }, [missing])

  return (
    <SessionContext value={{ userId, user: userId ? user : undefined, error, reload: refetch, selectUser }}>
      {children}
    </SessionContext>
  )
}

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('useSession doit être utilisé dans SessionProvider')
  return session
}
