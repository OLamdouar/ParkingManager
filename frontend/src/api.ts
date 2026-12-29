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
  data: Partial<{ parking_name: string; spot_number: number; plate: string; reason: string }>
}

export type ErrorKind =
  | 'offline'
  | 'timeout'
  | 'unavailable'
  | 'conflict'
  | 'invalid'
  | 'notFound'
  | 'other'

export class ApiError extends Error {
  constructor(
    /** Ce qui s'est passé. */
    message: string,
    /** Code HTTP, ou 0 si le serveur n'a pas répondu. */
    readonly status: number,
    readonly kind: ErrorKind,
    /** Ce que l'utilisateur peut faire. */
    readonly advice: string,
  ) {
    super(message)
  }
}

const READ_TIMEOUT = 5_000
const WRITE_TIMEOUT = 10_000

function serviceName(path: string): string {
  if (/^\/(users|vehicles)/.test(path)) return 'Le service Utilisateurs'
  if (path.startsWith('/notifications')) return 'Le service Notifications'
  return 'Le service Parkings'
}

const sentence = (text: string) => (/[.!?]$/.test(text) ? text : `${text}.`)

/** Traduit une réponse en erreur en un message clair : ce qui s'est passé, et que faire. */
export function toApiError(status: number, body: unknown, path: string): ApiError {
  const raw = (body as { detail?: unknown } | null)?.detail
  const detail = typeof raw === 'string' ? raw : ''
  if (status === 502 || status === 503 || status === 504) {
    // parking-service signale ainsi que c'est un autre service qui est en panne
    const name = detail.includes('Utilisateurs') ? 'Le service Utilisateurs' : serviceName(path)
    return new ApiError(
      `${name} est momentanément indisponible.`,
      status,
      'unavailable',
      'Réessayez dans un instant.',
    )
  }
  if (status === 409)
    return new ApiError(
      sentence(detail || "Cette action n'est plus possible"),
      status,
      'conflict',
      'Modifiez votre choix, puis réessayez.',
    )
  if (status === 422)
    return new ApiError(
      'Certaines informations ne sont pas valides.',
      status,
      'invalid',
      'Corrigez-les, puis réessayez.',
    )
  if (status === 404)
    return new ApiError(
      sentence(detail || 'Élément introuvable'),
      status,
      'notFound',
      'Il a peut-être été supprimé entre-temps.',
    )
  return new ApiError(
    'Une erreur inattendue est survenue.',
    status,
    'other',
    'Réessayez dans un instant.',
  )
}

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  /** Avec une clé, la demande peut être répétée : elle n'est exécutée qu'une fois. */
  key?: string,
): Promise<T> {
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (key) headers['Idempotency-Key'] = key
  let response: Response | undefined
  let payload: unknown = null
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(method === 'GET' ? READ_TIMEOUT : WRITE_TIMEOUT),
    })
    if (response.status === 204) return undefined as T
    payload = await response.json()
  } catch (error) {
    if ((error as Error).name === 'TimeoutError')
      throw new ApiError(
        `${serviceName(path)} met trop de temps à répondre.`,
        0,
        'timeout',
        method === 'GET' || key
          ? 'Réessayez dans un instant.'
          : 'Votre demande a peut-être abouti : vérifiez avant de recommencer.',
      )
    if (!response)
      throw new ApiError(
        'Le serveur est injoignable.',
        0,
        'offline',
        'Vérifiez votre connexion, puis réessayez.',
      )
    // Réponse illisible, par exemple une page HTML de la gateway
    if (response.ok) throw toApiError(500, null, path)
  }
  if (!response.ok) throw toApiError(response.status, payload, path)
  return payload as T
}

/** Clé unique d'une demande. (crypto.randomUUID n'existe qu'en HTTPS ou sur localhost.) */
export const newRequestKey = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')

export const api = {
  users: () => request<User[]>('GET', '/users'),
  user: (id: number) => request<User>('GET', `/users/${id}`),
  createUser: (data: Omit<User, 'id'>) => request<User>('POST', '/users', data),
  updateUser: (id: number, data: Omit<User, 'id'>) => request<User>('PATCH', `/users/${id}`, data),
  deleteUser: (id: number) => request<void>('DELETE', `/users/${id}`),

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
  reserve: (parkingId: number, userId: number, vehicleId: number, key: string) =>
    request<Reservation>(
      'POST',
      `/parkings/${parkingId}/reservations`,
      { user_id: userId, vehicle_id: vehicleId },
      key,
    ),
  cancelReservation: (id: number) => request<void>('DELETE', `/reservations/${id}`),

  notifications: (userId: number) =>
    request<Notification[]>('GET', `/notifications?user_id=${userId}`),
}
