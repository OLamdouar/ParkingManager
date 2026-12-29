import { afterEach, expect, test, vi } from 'vitest'
import { api, newRequestKey, toApiError, whenSignedOut } from './api'
import { retryDelay, shouldRetry } from './retry'

afterEach(() => vi.unstubAllGlobals())

test("garde le message envoyé par l'API en cas de conflit", () => {
  const error = toApiError(409, { detail: 'Email déjà utilisé' }, '/users')
  expect(error).toMatchObject({ kind: 'conflict', message: 'Email déjà utilisé.' })
})

test('une erreur de validation (détail en liste) donne un message lisible', () => {
  const error = toApiError(422, { detail: [{ msg: 'field required' }] }, '/users')
  expect(error).toMatchObject({ kind: 'invalid', message: expect.stringMatching(/informations/) })
})

test('une panne indique le service concerné', () => {
  expect(toApiError(503, null, '/users/1').message).toMatch(/^Le service Utilisateurs/)
  expect(toApiError(503, null, '/notifications?user_id=1').message).toMatch(/^Le service Notif/)
  expect(toApiError(504, null, '/reservations/1').message).toMatch(/^Le service Parkings/)
  // La réservation échoue parce que parking-service ne joint pas user-service
  const upstream = { detail: 'Service Utilisateurs indisponible' }
  expect(toApiError(503, upstream, '/parkings/1/reservations').message).toMatch(/Utilisateurs/)
})

test('une réservation envoie le bon corps et sa clé à la gateway', async () => {
  const fetch = vi.fn(async (_url: string, _init: RequestInit) => Response.json({ id: 1 }, { status: 201 }))
  vi.stubGlobal('fetch', fetch)
  await api.reserve(3, 2, 'cle-unique')
  const [url, init] = fetch.mock.calls[0]
  expect(url).toBe('/api/parkings/3/reservations')
  expect(init).toMatchObject({
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': 'cle-unique' },
    body: '{"vehicle_id":2}',
  })
})

test('chaque demande a une clé différente', () => {
  expect(newRequestKey()).toMatch(/^[0-9a-f]{32}$/)
  expect(newRequestKey()).not.toBe(newRequestKey())
})

test('une réponse 204 sans corps est acceptée', async () => {
  vi.stubGlobal('fetch', async () => new Response(null, { status: 204 }))
  await expect(api.cancelReservation(1)).resolves.toBeUndefined()
})

test('une page HTML en erreur (gateway) ne casse pas le client', async () => {
  vi.stubGlobal('fetch', async () => new Response('<html>', { status: 502 }))
  await expect(api.parkings()).rejects.toMatchObject({ status: 502, kind: 'unavailable' })
})

test('un serveur injoignable donne le statut 0', async () => {
  vi.stubGlobal('fetch', async () => {
    throw new TypeError('Failed to fetch')
  })
  await expect(api.parkings()).rejects.toMatchObject({ status: 0, kind: 'offline' })
})

test('une réponse trop lente devient une erreur claire', async () => {
  vi.stubGlobal('fetch', async () => {
    throw new DOMException('signal timed out', 'TimeoutError')
  })
  await expect(api.parkings()).rejects.toMatchObject({ kind: 'timeout' })
  // Une écriture sans clé a peut-être abouti : l'utilisateur doit vérifier
  await expect(api.deleteVehicle(1)).rejects.toMatchObject({ advice: expect.stringMatching(/vérifiez/) })
  await expect(api.reserve(1, 1, 'cle')).rejects.toMatchObject({
    advice: expect.not.stringMatching(/vérifiez/),
  })
})

test('seules les pannes passagères sont réessayées, deux fois au plus', () => {
  const down = toApiError(503, null, '/parkings')
  expect([0, 1, 2].map((failures) => shouldRetry(failures, down))).toEqual([true, true, false])
  for (const status of [404, 409, 422, 500])
    expect(shouldRetry(0, toApiError(status, null, '/parkings'))).toBe(false)
  expect([0, 1].map(retryDelay)).toEqual([500, 1000])
})

/** Faux serveur : le jeton est expiré tant que /auth/refresh n'a pas réussi. */
function expiredServer(refreshStatus: number) {
  let fresh = false
  const calls: string[] = []
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push(`${init.method} ${url}`)
    if (url === '/api/auth/refresh') {
      fresh = refreshStatus === 200
      return Response.json({}, { status: refreshStatus })
    }
    return fresh ? Response.json([]) : Response.json({ detail: 'Session expirée' }, { status: 401 })
  })
  return calls
}

test('un jeton expiré est renouvelé une seule fois, puis les demandes sont répétées', async () => {
  const calls = expiredServer(200)
  await Promise.all([api.reservations(), api.notifications(), api.vehicles(1)])
  expect(calls.filter((c) => c === 'POST /api/auth/refresh')).toHaveLength(1)
  expect(calls.filter((c) => c === 'GET /api/reservations')).toHaveLength(2)
})

test('une session terminée demande de se reconnecter', async () => {
  const signedOut = vi.fn()
  whenSignedOut(signedOut)
  const calls = expiredServer(401)
  await expect(api.reserve(1, 1, 'cle')).rejects.toMatchObject({ kind: 'signedOut' })
  expect(signedOut).toHaveBeenCalledOnce()
  expect(calls).toHaveLength(2) // la réservation n'est pas envoyée une deuxième fois
})

test('une panne pendant le renouvellement ne déconnecte pas', async () => {
  const signedOut = vi.fn()
  whenSignedOut(signedOut)
  expiredServer(503)
  await expect(api.reservations()).rejects.toMatchObject({ kind: 'unavailable' })
  expect(signedOut).not.toHaveBeenCalled()
})

test('un mauvais mot de passe ne ressemble pas à une session expirée', async () => {
  const body = { detail: 'Email ou mot de passe incorrect' }
  vi.stubGlobal('fetch', async () => Response.json(body, { status: 401 }))
  await expect(api.logIn({ email: 'a@b.fr', password: 'x' })).rejects.toMatchObject({
    kind: 'invalid',
    message: 'Email ou mot de passe incorrect.',
  })
})
