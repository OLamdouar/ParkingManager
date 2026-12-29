// Actions d'un utilisateur, communes aux deux scénarios : les mêmes requêtes que l'interface.
import http from 'k6/http'
import exec from 'k6/execution'
import { SharedArray } from 'k6/data'
import { Counter, Rate } from 'k6/metrics'

const BASE = __ENV.BASE_URL
const RUN = __ENV.RUN_ID
export const SMOKE = __ENV.SMOKE === '1'
export const USERS = Number(__ENV.USERS)
export const STADIUM_PARKINGS = Number(__ENV.STADIUM_PARKINGS)
export const PARKINGS = Number(__ENV.PARKINGS)

// Jetons préparés par run.py : tokens[0] est celui de l'utilisateur 1
const tokens = new SharedArray('tokens', () => JSON.parse(open('/tokens/tokens.json')))

const made = new Counter('reservations_made')
const refused = new Counter('reservations_refused')
const cancelled = new Counter('reservations_cancelled')
// 409 (plus de place) est une réponse normale. Tout le reste au-dessus de 400 est une erreur.
const errors = new Rate('request_errors')
http.setResponseCallback(http.expectedStatuses(200, 201, 204, 409))

export const options = {
  insecureSkipTLSVerify: true, // certificat auto-signé
  discardResponseBodies: false,
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  // Le nom du test pointe sur la gateway du cluster (sans objet avec Docker)
  hosts: __ENV.GATEWAY_IP ? { 'parking-load.test': __ENV.GATEWAY_IP } : {},
}

let token = '' // de la personne simulée en ce moment

function call(method, path, name, body, headers) {
  const response = http.request(method, `${BASE}/api${path}`, body ? JSON.stringify(body) : null, {
    headers: { 'Content-Type': 'application/json', ...headers },
    tags: { name },
    cookies: token ? { access_token: { value: token, replace: true } } : {},
    timeout: '10s',
  })
  errors.add(![200, 201, 204, 409].includes(response.status))
  return response
}

const read = (path, name) => {
  const response = call('GET', path, name)
  return response.status === 200 ? response.json() : null
}

// Un utilisateur différent à chaque passage : chacun a un véhicule, qui a le même numéro que lui
export const nextUser = () => (exec.scenario.iterationInTest % USERS) + 1

/** Une personne ouvre l'application : 9 sur 10 sont déjà connectées, les autres donnent leur mot de passe. */
export function arrive(user) {
  token = ''
  if (exec.scenario.iterationInTest % 10 > 0) {
    token = tokens[user - 1]
    return
  }
  const account = { email: `user${user}@load.test`, password: __ENV.PASSWORD }
  const response = call('POST', '/auth/login', 'POST login', account)
  if (response.status === 200) token = response.cookies.access_token[0].value
}

export const listParkings = () => read('/parkings', 'GET parkings')
export const listSpots = (id) => read(`/parkings/${id}/spots`, 'GET spots')

export function freeSpots(id) {
  const data = read(`/parkings/${id}/availability`, 'GET availability')
  return data === null ? 0 : data.availability.car.free
}

/** Réserve une place. Renvoie la réservation, ou null si le parking est complet. */
export function reserve(user, parking) {
  const response = call(
    'POST',
    `/parkings/${parking}/reservations`,
    'POST reservation',
    { vehicle_id: user },
    // Une clé par demande, comme l'interface
    { 'Idempotency-Key': `${RUN}-${exec.scenario.iterationInTest}-${parking}-${exec.vu.iterationInInstance}-${Date.now()}` },
  )
  if (response.status === 201) {
    made.add(1)
    return response.json()
  }
  if (response.status === 409) refused.add(1)
  return null
}

export function cancel(reservation) {
  const response = call('DELETE', `/reservations/${reservation.id}`, 'DELETE reservation')
  if (response.status === 204) cancelled.add(1)
}

export const random = (min, max) => min + Math.floor(Math.random() * (max - min + 1))

export const handleSummary = (data) => ({ '/out/summary.json': JSON.stringify(data) })
