import type { Notification } from './api'

const KEY = 'parking.lastRead'
const key = (userId: number) => `${KEY}.${userId}`

export const lastRead = (userId: number) => Number(localStorage.getItem(key(userId))) || 0

export function markRead(userId: number, notifications: Notification[]) {
  const latest = Math.max(lastRead(userId), ...notifications.map((n) => n.id))
  localStorage.setItem(key(userId), String(latest))
}

export const unreadCount = (userId: number, notifications: Notification[]) =>
  notifications.filter((n) => n.id > lastRead(userId)).length

const REASONS: Record<string, string> = {
  vehicle_deleted: 'véhicule supprimé',
  user_deleted: 'profil supprimé',
  parking_deleted: 'parking supprimé',
}

export function title({ event, data, message }: Notification): string {
  if (event === 'reservation.created')
    return `Place ${data.spot_number} réservée au parking ${data.parking_name}`
  if (event === 'reservation.cancelled' && data.reason)
    return `Place ${data.spot_number} annulée au parking ${data.parking_name} : ${REASONS[data.reason] ?? 'réservation supprimée'}`
  if (event === 'reservation.cancelled')
    return `Réservation de la place ${data.spot_number} annulée au parking ${data.parking_name}`
  return message
}
