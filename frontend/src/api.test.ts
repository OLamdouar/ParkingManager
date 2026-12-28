import { afterEach, expect, test, vi } from 'vitest'
import { api, errorMessage } from './api'

afterEach(() => vi.unstubAllGlobals())

test("affiche le message envoyé par l'API", () => {
  expect(errorMessage(409, { detail: 'Email déjà utilisé' })).toBe('Email déjà utilisé')
})

test('une erreur de validation (détail en liste) donne un message lisible', () => {
  expect(errorMessage(422, { detail: [{ msg: 'field required' }] })).toMatch(/champs/)
})

test('une réservation envoie le bon corps à la gateway', async () => {
  const fetch = vi.fn(async () => Response.json({ id: 1 }, { status: 201 }))
  vi.stubGlobal('fetch', fetch)
  await api.reserve(3, 1, 2)
  expect(fetch).toHaveBeenCalledWith('/api/parkings/3/reservations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{"user_id":1,"vehicle_id":2}',
  })
})

test('une réponse 204 sans corps est acceptée', async () => {
  vi.stubGlobal('fetch', async () => new Response(null, { status: 204 }))
  await expect(api.cancelReservation(1)).resolves.toBeUndefined()
})

test('une page HTML en erreur (gateway) ne casse pas le client', async () => {
  vi.stubGlobal('fetch', async () => new Response('<html>', { status: 502 }))
  await expect(api.parkings()).rejects.toMatchObject({ status: 502 })
})

test('un serveur injoignable donne le statut 0', async () => {
  vi.stubGlobal('fetch', async () => {
    throw new TypeError('Failed to fetch')
  })
  await expect(api.parkings()).rejects.toMatchObject({ status: 0 })
})
