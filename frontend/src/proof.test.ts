import { sha256 } from '@noble/hashes/sha2.js'
import { bytesToHex, utf8ToBytes } from '@noble/hashes/utils.js'
import { expect, test } from 'vitest'
import { solve } from './proof'

test('la réponse trouvée est celle que le serveur attend', () => {
  const challenge = 'question.' + 'x'.repeat(200)
  const solution = solve({ challenge, bits: 12 })
  const digest = bytesToHex(sha256(utf8ToBytes(`${challenge}${solution}`)))
  expect(digest).toMatch(/^000/) // 12 bits à zéro
})
