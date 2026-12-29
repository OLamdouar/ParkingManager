import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError, type Parking, type Reservation, type User } from './api'
import { useToast } from './components/Toast'
import { errorText } from './components/ui'
import { isTemporary, retryDelay, shouldRetry } from './retry'
import { recall, remember } from './storage'

/** Actualisation périodique. Si le premier chargement échoue, l'erreur reste affichée avec un bouton. */
export const every = (ms: number) => (query: { state: { data: unknown; status: string } }) =>
  query.state.status === 'error' && query.state.data === undefined ? false : ms

/** Garde aussi le résultat dans le navigateur, pour l'afficher sans réseau. */
const saving = <T,>(name: string, load: () => Promise<T>, allowed = () => true) => async () => {
  const data = await load()
  if (allowed()) remember(name, data)
  return data
}

/** Requêtes propres à la personne connectée ; inactives sans connexion. */
export const useVehicles = (userId: number | null) =>
  useQuery({
    queryKey: ['vehicles', userId],
    queryFn: () => api.vehicles(userId!),
    enabled: userId !== null,
  })

export const useReservations = (userId: number | null) =>
  useQuery({
    queryKey: ['reservations', userId],
    // Une réponse arrivée après la déconnexion ne doit pas rester sur l'appareil
    queryFn: saving('reservations', api.reservations, () => recall<User>('user')?.id === userId),
    // Dans un parking souterrain sans réseau, on doit pouvoir retrouver son numéro de place
    initialData: () => (userId ? (recall<Reservation[]>('reservations') ?? undefined) : undefined),
    initialDataUpdatedAt: 0,
    enabled: userId !== null,
    refetchInterval: every(10_000),
  })

export const useNotifications = (userId: number | null) =>
  useQuery({
    queryKey: ['notifications', userId],
    queryFn: api.notifications,
    enabled: userId !== null,
    refetchInterval: every(5_000),
  })

export const useParkings = () =>
  useQuery({
    queryKey: ['parkings'],
    queryFn: saving('parkings', api.parkings),
    initialData: () => recall<Parking[]>('parkings') ?? undefined,
    initialDataUpdatedAt: 0,
  })

/** Mutation qui rafraîchit toutes les données affichées et annonce le résultat. */
export function useAction<Input, Output>(
  action: (input: Input) => Promise<Output>,
  options: {
    success: string | ((output: Output, input: Input) => string)
    /** Ce qui a échoué, ex. « Place non modifiée ». Sans titre, l'appelant affiche l'erreur. */
    failure?: string
    onSuccess?: (output: Output) => void
    /** Nouvelles tentatives automatiques : seulement si répéter la demande est sans risque. */
    repeatable?: boolean
  },
) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const mutation = useMutation<Output, Error, Input>({
    mutationFn: action,
    retry: options.repeatable ? shouldRetry : false,
    retryDelay,
    onSuccess: (output, input) => {
      const { success } = options
      toast({ title: typeof success === 'function' ? success(output, input) : success })
      options.onSuccess?.(output)
    },
    onError: (error, input) => {
      if (error instanceof ApiError && error.kind === 'signedOut') {
        // La page revient à l'écran de connexion : son message d'erreur ne serait plus visible
        toast({ kind: 'error', title: options.failure ?? 'Demande non envoyée', text: errorText(error) })
        return
      }
      if (!options.failure) return
      toast({
        kind: 'error',
        title: options.failure,
        text: errorText(error),
        retry: isTemporary(error) ? () => mutation.mutate(input) : undefined,
      })
    },
    onSettled: () => queryClient.invalidateQueries(),
  })
  return mutation
}
