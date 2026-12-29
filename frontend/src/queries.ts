import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'
import { useToast } from './components/Toast'

/** Requêtes propres au profil actif ; inactives tant qu'aucun profil n'est choisi. */
export const useVehicles = (userId: number | null) =>
  useQuery({
    queryKey: ['vehicles', userId],
    queryFn: () => api.vehicles(userId!),
    enabled: userId !== null,
  })

export const useReservations = (userId: number | null) =>
  useQuery({
    queryKey: ['reservations', userId],
    queryFn: () => api.reservations(userId!),
    enabled: userId !== null,
    refetchInterval: 10_000,
  })

export const useNotifications = (userId: number | null) =>
  useQuery({
    queryKey: ['notifications', userId],
    queryFn: () => api.notifications(userId!),
    enabled: userId !== null,
    refetchInterval: 5_000,
  })

export const useParkings = () => useQuery({ queryKey: ['parkings'], queryFn: api.parkings })

/** Mutation qui rafraîchit toutes les données affichées et annonce le résultat. */
export function useAction<Input, Output>(
  action: (input: Input) => Promise<Output>,
  options: {
    success: string | ((output: Output, input: Input) => string)
    onSuccess?: (output: Output) => void
    /** L'appelant affiche lui-même l'erreur (formulaires). */
    inlineError?: boolean
  },
) {
  const queryClient = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: action,
    onSuccess: (output, input) => {
      toast(typeof options.success === 'function' ? options.success(output, input) : options.success)
      options.onSuccess?.(output)
    },
    onError: (error) => {
      if (!options.inlineError) toast(error.message, 'error')
    },
    onSettled: () => queryClient.invalidateQueries(),
  })
}
