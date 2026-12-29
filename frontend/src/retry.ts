/** Nouvelles tentatives automatiques, seulement quand répéter la demande est sans risque. */
import { ApiError } from './api'

const MAX_RETRIES = 2

/** Une panne peut être passagère. Une erreur 4xx donnerait toujours la même réponse. */
export const isTemporary = (error: unknown) =>
  error instanceof ApiError && ['offline', 'timeout', 'unavailable'].includes(error.kind)

export const shouldRetry = (failures: number, error: unknown) =>
  failures < MAX_RETRIES && isTemporary(error)

/** 0,5 s puis 1 s. */
export const retryDelay = (failures: number) => 500 * 2 ** failures
