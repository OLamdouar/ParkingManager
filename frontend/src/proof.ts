/**
 * Calcul anti-robots, demandé avant de créer un compte (voir user-service/src/services/proof.py).
 * Trouver un nombre tel que SHA-256(question + nombre) commence par `bits` zéros : il faut en
 * essayer beaucoup, mais le serveur vérifie la réponse en un seul calcul.
 */
import { sha256 } from '@noble/hashes/sha2.js'
import { utf8ToBytes } from '@noble/hashes/utils.js'

export interface Challenge {
  challenge: string
  bits: number
}

export function solve({ challenge, bits }: Challenge): number {
  // La question est la même à chaque essai : son début n'est calculé qu'une fois
  const start = sha256.create().update(utf8ToBytes(challenge))
  for (let n = 0; ; n++) {
    const digest = start.clone().update(utf8ToBytes(String(n))).digest()
    const first = ((digest[0] << 24) | (digest[1] << 16) | (digest[2] << 8) | digest[3]) >>> 0
    if (bits === 0 || first >>> (32 - bits) === 0) return n
  }
}

/** Dans un autre thread : la page ne se fige pas pendant le calcul. */
export const solveInBackground = (question: Challenge) =>
  new Promise<number>((resolve, reject) => {
    const worker = new Worker(new URL('./proof.worker.ts', import.meta.url), { type: 'module' })
    worker.onmessage = (event: MessageEvent<number>) => {
      worker.terminate()
      resolve(event.data)
    }
    worker.onerror = () => {
      worker.terminate()
      reject(new Error('Vérification anti-robot impossible. Rechargez la page, puis réessayez.'))
    }
    worker.postMessage(question)
  })
