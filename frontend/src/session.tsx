/**
 * Personne connectée.
 *
 * La connexion elle-même est dans des cookies que JavaScript ne peut pas lire. Ici, on garde
 * seulement qui est connecté, pour afficher l'application tout de suite, même hors connexion.
 */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, ApiError, whenSignedOut, type User } from './api'
import { useToast } from './components/Toast'
import { forget, recall, remember } from './storage'

interface Session {
  user: User | null
  userId: number | null
  isAdmin: boolean
  signIn: (user: User) => void
  signOut: () => void
}
const SessionContext = createContext<Session | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [known, setKnown] = useState<User | null>(() => recall<User>('user'))
  const { data, error } = useQuery({ queryKey: ['me'], queryFn: api.me, enabled: known !== null })
  const user = known && (data ?? known)

  const signIn = useCallback(
    (next: User) => {
      queryClient.clear()
      remember('user', next)
      setKnown(next)
    },
    [queryClient],
  )
  const signOut = useCallback(() => {
    forget() // rien de personnel ne reste sur l'appareil
    setKnown(null)
    queryClient.clear()
  }, [queryClient])

  useEffect(() => {
    if (data) remember('user', data)
  }, [data])
  // Compte supprimé depuis un autre appareil
  const missing = error instanceof ApiError && error.status === 404
  useEffect(() => {
    if (missing) signOut()
  }, [missing, signOut])
  useEffect(() => {
    whenSignedOut((method) => {
      signOut()
      if (method !== 'GET') return // useAction annonce déjà que la demande n'est pas partie
      toast({ kind: 'error', title: 'Session expirée', text: 'Connectez-vous à nouveau pour continuer.' })
    })
  }, [signOut, toast])

  return (
    <SessionContext
      value={{ user, userId: user?.id ?? null, isAdmin: user?.is_admin ?? false, signIn, signOut }}
    >
      {children}
    </SessionContext>
  )
}

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('useSession doit être utilisé dans SessionProvider')
  return session
}
