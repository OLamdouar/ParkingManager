import { useMemo } from 'react'
import { encode } from 'uqr'
import type { Reservation } from '../api'
import { Dialog, Plate } from './ui'

/** « 3F9A0C12B7E4 » devient « 3F9A 0C12 B7E4 », plus facile à lire et à dicter. */
export const readable = (code: string) => code.replace(/(.{4})(?=.)/g, '$1 ')

/** Dessiné par le navigateur : le billet s'affiche aussi sans réseau. */
function QrCode({ text }: { text: string }) {
  const { size, path } = useMemo(() => {
    const { data, size } = encode(text, { border: 4, ecc: 'M' })
    const squares = data.flatMap((row, y) => row.flatMap((dark, x) => (dark ? `M${x} ${y}h1v1h-1z` : [])))
    return { size, path: squares.join('') }
  }, [text])
  return (
    <svg className="qr" viewBox={`0 0 ${size} ${size}`} role="img" aria-label="QR code du billet" shapeRendering="crispEdges">
      <rect width={size} height={size} fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  )
}

export function Ticket({
  reservation,
  code,
  parking,
  onClose,
}: {
  reservation: Reservation
  code: string
  parking: string
  onClose: () => void
}) {
  return (
    <Dialog title={parking} onClose={onClose}>
      <div className="ticket">
        <QrCode text={`${location.origin}/billet/${code}`} />
        <p className="ticket-code">{readable(code)}</p>
        <div className="ticket-facts">
          <span className="spot-number">
            <span>Place</span>
            <b>{reservation.spot_number}</b>
          </span>
          <Plate>{reservation.plate}</Plate>
        </div>
      </div>
      <p className="muted">À présenter à l'entrée. Si le QR code ne passe pas, donnez le code écrit dessous.</p>
      <button type="button" className="button button-quiet" onClick={onClose}>
        Fermer
      </button>
    </Dialog>
  )
}
