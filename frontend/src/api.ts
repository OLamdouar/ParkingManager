/** Client de l'API REST. Toutes les requêtes passent par la gateway, sous /api. */

export type VehicleType = 'car' | 'motorcycle'
export type SpotStatus = 'free' | 'occupied' | 'reserved'

export interface User {
  id: number
  name: string
  email: string
}
export interface Vehicle {
  id: number
  user_id: number
  plate: string
  vehicle_type: VehicleType
}
export interface Parking {
  id: number
  name: string
  address: string
  car_spots: number
  motorcycle_spots: number
}
export interface Availability {
  parking_id: number
  availability: Record<VehicleType, { total: number; free: number }>
}
export interface Spot {
  id: number
  parking_id: number
  number: number
  vehicle_type: VehicleType
  status: SpotStatus
}
export interface Reservation {
  id: number
  parking_id: number
  spot_id: number
  spot_number: number
  user_id: number
  vehicle_id: number
  plate: string
  vehicle_type: VehicleType
}
export interface Notification {
  id: number
  event: string
  user_id: number | null
  message: string
  timestamp: string | null
  data: Partial<{ parking_name: string; spot_number: number; plate: string }>
}

export class ApiError extends Error {
  constructor(
    message: string,
    /** Code HTTP, ou 0 si le serveur n'a pas répondu. */
    readonly status: number,
  ) {
    super(message)
  }
}

export function errorMessage(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (status === 422) return 'Certains champs ne sont pas valides. Vérifiez-les puis réessayez.'
  return 'Le service ne répond pas correctement. Réessayez dans un instant.'
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('Serveur injoignable. Vérifiez votre connexion puis réessayez.', 0)
  }
  if (response.status === 204) return undefined as T
  const payload = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(errorMessage(response.status, payload), response.status)
  return payload as T
}

export const api = {
  users: () => request<User[]>('GET', '/users'),
  user: (id: number) => request<User>('GET', `/users/${id}`),
  createUser: (data: Omit<User, 'id'>) => request<User>('POST', '/users', data),
  updateUser: (id: number, data: Omit<User, 'id'>) => request<User>('PATCH', `/users/${id}`, data),

  vehicles: (userId: number) => request<Vehicle[]>('GET', `/users/${userId}/vehicles`),
  addVehicle: (userId: number, data: Pick<Vehicle, 'plate' | 'vehicle_type'>) =>
    request<Vehicle>('POST', `/users/${userId}/vehicles`, data),
  deleteVehicle: (id: number) => request<void>('DELETE', `/vehicles/${id}`),

  parkings: () => request<Parking[]>('GET', '/parkings'),
  parking: (id: number) => request<Parking>('GET', `/parkings/${id}`),
  createParking: (data: Omit<Parking, 'id'>) => request<Parking>('POST', '/parkings', data),
  updateParking: (id: number, data: Pick<Parking, 'name' | 'address'>) =>
    request<Parking>('PATCH', `/parkings/${id}`, data),
  deleteParking: (id: number) => request<void>('DELETE', `/parkings/${id}`),
  availability: (id: number) => request<Availability>('GET', `/parkings/${id}/availability`),
  spots: (parkingId: number) => request<Spot[]>('GET', `/parkings/${parkingId}/spots`),
  setSpotStatus: (id: number, status: SpotStatus) =>
    request<Spot>('PATCH', `/spots/${id}`, { status }),

  reservations: (userId: number) => request<Reservation[]>('GET', `/reservations?user_id=${userId}`),
  reserve: (parkingId: number, userId: number, vehicleId: number) =>
    request<Reservation>('POST', `/parkings/${parkingId}/reservations`, {
      user_id: userId,
      vehicle_id: vehicleId,
    }),
  cancelReservation: (id: number) => request<void>('DELETE', `/reservations/${id}`),

  notifications: (userId: number) =>
    request<Notification[]>('GET', `/notifications?user_id=${userId}`),
}
