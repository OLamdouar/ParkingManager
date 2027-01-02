import { QrCode } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Reservation } from '../api'
import { Ticket } from '../components/Ticket'
import { Confirm, Empty, ErrorNotice, Loading, NeedSignIn, Plate } from '../components/ui'
import { useAction, useParkings, useReservations } from '../queries'
import { useSession } from '../session'

export function Reservations() {
  const { userId } = useSession()
  const { data, error, refetch } = useReservations(userId)
  const parkings = useParkings()
  const [shown, setShown] = useState<Reservation | null>(null)
  const [cancelling, setCancelling] = useState<Reservation | null>(null)
  const cancel = useAction((r: Reservation) => api.cancelReservation(r.id), {
    success: (_, r) => `Réservation annulée, la place ${r.spot_number} est libre`,
    onSuccess: () => setCancelling(null),
  })
  const parkingName = (id: number) => parkings.data?.find((p) => p.id === id)?.name ?? 'Parking'

  return (
    <>
      <header className="page-head">
        <h1>Mes réservations</h1>
      </header>
      {userId === null ? (
        <NeedSignIn reason="Vos réservations sont liées à votre compte." />
      ) : error && !data ? (
        <ErrorNotice error={error} retry={refetch} />
      ) : !data ? (
        <Loading />
      ) : data.length === 0 ? (
        <Empty title="Aucune réservation en cours">
          <p>Choisissez un parking pour réserver une place.</p>
          <Link className="button" to="/">
            Voir les parkings
          </Link>
        </Empty>
      ) : (
        <ul className="rows">
          {data.map((r) => (
            <li key={r.id} className="row">
              <span className="spot-number">
                <span>Place</span>
                <b>{r.spot_number}</b>
              </span>
              <span className="row-main">
                <Link to={`/parkings/${r.parking_id}`}>{parkingName(r.parking_id)}</Link>
                <Plate>{r.plate}</Plate>
              </span>
              <span className="actions row-actions">
                {r.code && (
                  <button type="button" className="button button-quiet" onClick={() => setShown(r)}>
                    <QrCode size={18} aria-hidden="true" /> Billet
                  </button>
                )}
                <button type="button" className="button button-text-danger" onClick={() => { cancel.reset(); setCancelling(r) }}>
                  Annuler
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {shown?.code && (
        <Ticket reservation={shown} code={shown.code} parking={parkingName(shown.parking_id)} onClose={() => setShown(null)} />
      )}
      {cancelling && (
        <Confirm
          title="Annuler cette réservation ?"
          action="Annuler la réservation"
          pending={cancel.isPending}
          error={cancel.error}
          onConfirm={() => cancel.mutate(cancelling)}
          onClose={() => setCancelling(null)}
        >
          La place {cancelling.spot_number} du parking {parkingName(cancelling.parking_id)} sera
          proposée à quelqu'un d'autre.
        </Confirm>
      )}
    </>
  )
}
