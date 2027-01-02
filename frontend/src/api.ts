/** Client de l'API REST. Toutes les requêtes passent par la gateway, sous /api. */
import { solveInBackground, type Challenge } from './proof'

export type VehicleType = 'car' | 'motorcycle'
export type SpotStatus = 'free' | 'occupied' | 'reserved'

export interface User {
  id: number
  name: string
  email: string
  is_admin: boolean
}
export type UserInput = Pick<User, 'name' | 'email'>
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
  /** Code du billet. Absent des réservations gardées sur l'appareil par une ancienne version. */
  code?: string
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
  | 'signedOut'
  | 'forbidden'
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
  if (/^\/(users|vehicles|auth)/.test(path)) return 'Le service Utilisateurs'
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
  if (status === 401 && path === '/auth/login')
    return new ApiError(sentence(detail), status, 'invalid', 'Vérifiez-les, puis réessayez.')
  if (status === 401)
    return new ApiError(
      'Votre session a expiré.',
      status,
      'signedOut',
      'Connectez-vous à nouveau, puis recommencez.',
    )
  if (status === 403)
    return new ApiError(sentence(detail || 'Action non autorisée'), status, 'forbidden', '')
  if (status === 429) return new ApiError(sentence(detail || "Trop d'essais"), status, 'other', '')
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

/** Appelé quand la session est terminée et qu'il faut redonner son mot de passe. */
let onSignedOut = (_method: string) => {}
export const whenSignedOut = (callback: (method: string) => void) => {
  onSignedOut = callback
}

/**
 * Le jeton de connexion ne dure que 15 minutes : au premier refus, il est renouvelé en silence,
 * puis la demande est répétée. C'est sans risque : une demande refusée n'a pas été exécutée.
 */
async function request<T>(method: string, path: string, body?: unknown, key?: string): Promise<T> {
  try {
    return await send<T>(method, path, body, key)
  } catch (error) {
    if (!(error instanceof ApiError) || error.kind !== 'signedOut') throw error
  }
  try {
    await renew()
    return await send<T>(method, path, body, key)
  } catch (error) {
    if (error instanceof ApiError && error.kind === 'signedOut') onSignedOut(method)
    throw error
  }
}

/** Plusieurs demandes refusées en même temps attendent le même renouvellement. */
let renewal: Promise<User> | null = null
const renew = () =>
  (renewal ??= send<User>('POST', '/auth/refresh').finally(() => {
    renewal = null
  }))

async function send<T>(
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
  // Les cookies de connexion sont posés par le serveur, et invisibles pour ce code
  register: async (data: UserInput & { password: string }) => {
    const question = await send<Challenge>('GET', '/auth/challenge')
    const proof = { challenge: question.challenge, solution: await solveInBackground(question) }
    return send<User>('POST', '/auth/register', { ...data, proof })
  },
  logIn: (data: { email: string; password: string }) => send<User>('POST', '/auth/login', data),
  logOut: () => send<void>('POST', '/auth/logout'),

  me: () => request<User>('GET', '/users/me'),
  updateUser: (id: number, data: UserInput) => request<User>('PATCH', `/users/${id}`, data),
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

  reservations: () => request<Reservation[]>('GET', '/reservations'),
  reserve: (parkingId: number, vehicleId: number, key: string) =>
    request<Reservation>(
      'POST',
      `/parkings/${parkingId}/reservations`,
      { vehicle_id: vehicleId },
      key,
    ),
  ticket: (code: string) => request<Reservation>('GET', `/reservations/code/${encodeURIComponent(code)}`),
  cancelReservation: (id: number) => request<void>('DELETE', `/reservations/${id}`),

  notifications: () => request<Notification[]>('GET', '/notifications'),
}
